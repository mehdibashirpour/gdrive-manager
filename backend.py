"""Backend logic for Google Drive Manager (rclone + systemd user mounts)."""

from __future__ import annotations

import configparser
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

APP_ID = "io.github.mehdibashirpour.GDriveManager"
APP_NAME = "Google Drive Manager"
APP_VERSION = "1.2.0"
REPO_URL = "https://github.com/mehdibashirpour/gdrive-manager"
ISSUES_URL = f"{REPO_URL}/issues"

HOME = Path.home()
RCLONE_CONF_PATH = HOME / ".config" / "rclone" / "rclone.conf"
SYSTEMD_USER_DIR = HOME / ".config" / "systemd" / "user"
APP_CONFIG_DIR = HOME / ".config" / "gdrive-manager"
APP_SETTINGS_PATH = APP_CONFIG_DIR / "settings.json"
GTK_BOOKMARKS_PATH = HOME / ".config" / "gtk-3.0" / "bookmarks"
RCLONE_CACHE_DIR = HOME / ".cache" / "rclone"

CACHE_MODES = ["full", "writes", "minimal", "off"]
CACHE_SIZES = ["512M", "1G", "2G", "5G", "10G"]
POLL_INTERVALS = ["1m", "5m", "15m", "30m"]


@dataclass
class QuotaInfo:
    used: int
    total: int
    free: int

    @property
    def fraction(self) -> float:
        if self.total <= 0:
            return 0.0
        return max(0.0, min(1.0, self.used / self.total))

    @property
    def percent(self) -> int:
        return int(round(self.fraction * 100))

    @property
    def label(self) -> str:
        if self.total > 0:
            return f"{format_bytes(self.used)} of {format_bytes(self.total)} used ({self.percent}%)"
        return f"{format_bytes(self.used)} used"


@dataclass
class AccountConfig:
    remote_name: str
    display_name: str
    mount_path: str
    auto_mount: bool = True
    vfs_cache_mode: str = "full"
    vfs_cache_max_size: str = "2G"
    vfs_cache_max_age: str = "24h"
    dir_cache_time: str = "72h"
    poll_interval: str = "1m"
    show_bookmark: bool = False
    # Runtime status fields
    status: str = "stopped"  # mounted | starting | stopped | failed | unconfigured
    service_active: bool = False
    is_mounted: bool = False
    quota: Optional[QuotaInfo] = None
    last_error: str = ""

    @property
    def service_name(self) -> str:
        return f"rclone-{self.remote_name}.service"

    @property
    def unit_path(self) -> Path:
        return SYSTEMD_USER_DIR / self.service_name


def find_rclone_bin() -> Optional[str]:
    """Locate the rclone binary, checking ~/.local/bin first."""
    local_bin = HOME / ".local" / "bin" / "rclone"
    if local_bin.is_file() and os.access(local_bin, os.X_OK):
        return str(local_bin)
    return shutil.which("rclone")


def find_fusermount_bin() -> Optional[str]:
    """Locate fusermount3 or fusermount."""
    return shutil.which("fusermount3") or shutil.which("fusermount")


def is_distro_managed() -> bool:
    """Return True when installed via a Debian/Ubuntu official distro package."""
    marker = Path(__file__).resolve().parent / ".distro-managed"
    return marker.is_file() or os.environ.get("GDRIVE_MANAGER_DISTRO_MANAGED") == "1"


def detect_rclone_arch() -> str:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "amd64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    if machine.startswith("armv7"):
        return "arm-v7"
    raise RuntimeError(f"Unsupported CPU architecture: {machine}")


def slugify_remote(name: str, existing: set[str] | None = None) -> str:
    """Create a valid, unique rclone remote name from a display name."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    if not cleaned:
        cleaned = "account"
    base = cleaned if cleaned.startswith("gdrive") else f"gdrive-{cleaned}"
    candidate = base
    existing = existing or set()
    idx = 2
    while candidate in existing:
        candidate = f"{base}-{idx}"
        idx += 1
    return candidate


def sanitize_folder_name(display_name: str, fallback: str = "GoogleDrive") -> str:
    """Turn a display name into a clean folder name for the Ubuntu Files sidebar."""
    cleaned = re.sub(r"[/\\:*?\"<>|]+", "-", display_name.strip()).strip(" .")
    return cleaned or fallback


def mount_path_for_display_name(
    display_name: str,
    base_dir: Path = HOME,
    fallback: str = "GoogleDrive",
    current_mount_path: Optional[str] = None,
) -> str:
    """Compute a mount folder named after display_name so Ubuntu Files shows that exact label.

    If a non-empty local directory already exists at that path (and isn't this account's
    current mount), falls back to '<Display Name> (Google Drive)' to avoid shadowing local files.
    """
    safe_name = sanitize_folder_name(display_name, fallback=fallback)
    candidate = base_dir / safe_name
    current_resolved = Path(current_mount_path).resolve() if current_mount_path else None

    if candidate.exists() and (current_resolved is None or candidate.resolve() != current_resolved):
        is_non_empty = candidate.is_dir() and any(candidate.iterdir())
        if not candidate.is_dir() or is_non_empty or os.path.ismount(candidate):
            candidate = base_dir / f"{safe_name} (Google Drive)"
    return str(candidate)


def default_mount_path_for(display_name: str, remote_name: str, base_dir: Path = HOME) -> str:
    """Compute a clean default mount folder inside base_dir."""
    return mount_path_for_display_name(
        display_name=display_name,
        base_dir=base_dir,
        fallback=remote_name or "GoogleDrive",
    )


def format_bytes(num_bytes: int | float | None) -> str:
    if num_bytes is None or num_bytes < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    value = float(num_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{value:.1f} PB"


def verify_sha256(file_path: Path, sums_text: str, filename: str) -> bool:
    """Verify file SHA256 digest against an rclone SHA256SUMS manifest."""
    expected: Optional[str] = None
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            expected = parts[0].lower()
            break
    if not expected:
        return False

    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().lower() == expected


class GDriveBackend:
    """Manages Google Drive rclone remotes, systemd user services, and bookmarks."""

    def __init__(
        self,
        rclone_conf: Path = RCLONE_CONF_PATH,
        systemd_dir: Path = SYSTEMD_USER_DIR,
        settings_path: Path = APP_SETTINGS_PATH,
        bookmarks_path: Path = GTK_BOOKMARKS_PATH,
        cache_dir: Path = RCLONE_CACHE_DIR,
    ) -> None:
        self.rclone_conf = Path(rclone_conf)
        self.systemd_dir = Path(systemd_dir)
        self.settings_path = Path(settings_path)
        self.bookmarks_path = Path(bookmarks_path)
        self.cache_dir = Path(cache_dir)

    # ------------------------------------------------------------------
    # System info & rclone installation
    # ------------------------------------------------------------------
    def get_rclone_version(self) -> tuple[bool, str]:
        rclone = find_rclone_bin()
        if not rclone:
            return False, "Not installed"
        try:
            proc = subprocess.run(
                [rclone, "version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0:
                first_line = proc.stdout.strip().splitlines()[0]
                return True, f"{first_line} ({rclone})"
            return False, proc.stderr.strip() or "Failed to run rclone"
        except Exception as exc:
            return False, str(exc)

    def get_fuse_status(self) -> tuple[bool, str]:
        fuse = find_fusermount_bin()
        if not fuse:
            return False, "Not installed (run: sudo apt install fuse3)"
        return True, fuse

    def install_or_update_rclone(
        self,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Download, SHA256-verify, and install the latest official rclone binary to ~/.local/bin."""
        arch = detect_rclone_arch()
        if on_progress:
            on_progress("Checking latest rclone version...")

        with urllib.request.urlopen("https://downloads.rclone.org/version.txt", timeout=20) as resp:
            version_line = resp.read().decode("utf-8").strip()
        parts = version_line.split()
        if len(parts) < 2:
            raise RuntimeError(f"Unexpected version format: {version_line}")
        version = parts[1]

        zip_name = f"rclone-{version}-linux-{arch}.zip"
        base_url = f"https://downloads.rclone.org/{version}"

        with tempfile.TemporaryDirectory(prefix="gdrive-rclone-") as tmp:
            tmp_dir = Path(tmp)
            zip_path = tmp_dir / zip_name

            if on_progress:
                on_progress(f"Downloading rclone {version}...")
            urllib.request.urlretrieve(f"{base_url}/{zip_name}", zip_path)

            if on_progress:
                on_progress("Verifying SHA256 checksum...")
            with urllib.request.urlopen(f"{base_url}/SHA256SUMS", timeout=20) as resp:
                sums_text = resp.read().decode("utf-8")

            if not verify_sha256(zip_path, sums_text, zip_name):
                raise RuntimeError("SHA256 checksum verification failed for downloaded rclone archive.")

            if on_progress:
                on_progress("Installing rclone to ~/.local/bin/rclone...")
            target_dir = HOME / ".local" / "bin"
            target_dir.mkdir(parents=True, exist_ok=True)
            target_bin = target_dir / "rclone"
            staging_bin = target_dir / ".rclone.tmp"

            with zipfile.ZipFile(zip_path) as zf:
                member = next((m for m in zf.namelist() if m.endswith("/rclone")), None)
                if not member:
                    raise RuntimeError("rclone binary not found in downloaded archive.")
                with zf.open(member) as src, staging_bin.open("wb") as dst:
                    shutil.copyfileobj(src, dst)

            os.chmod(staging_bin, 0o755)
            os.replace(staging_bin, target_bin)

        return version

    # ------------------------------------------------------------------
    # App settings persistence
    # ------------------------------------------------------------------
    def _load_meta(self) -> dict:
        if not self.settings_path.is_file():
            return {"accounts": {}, "prefs": {}}
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("accounts", {})
                data.setdefault("prefs", {})
                return data
        except Exception:
            pass
        return {"accounts": {}, "prefs": {}}

    def _save_meta(self, data: dict) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def get_global_prefs(self) -> dict:
        """Return global default preferences for new accounts."""
        prefs = self._load_meta().get("prefs", {})
        return {
            "default_mount_base": prefs.get("default_mount_base", str(HOME)),
            "default_cache_mode": prefs.get("default_cache_mode", "full"),
            "default_cache_size": prefs.get("default_cache_size", "2G"),
            "default_poll_interval": prefs.get("default_poll_interval", "1m"),
        }

    def save_global_prefs(self, prefs: dict) -> None:
        meta = self._load_meta()
        meta["prefs"] = {
            "default_mount_base": prefs.get("default_mount_base", str(HOME)),
            "default_cache_mode": prefs.get("default_cache_mode", "full"),
            "default_cache_size": prefs.get("default_cache_size", "2G"),
            "default_poll_interval": prefs.get("default_poll_interval", "1m"),
        }
        self._save_meta(meta)

    def get_total_cache_bytes(self) -> int:
        """Compute total local rclone VFS cache size in bytes."""
        total = 0
        for sub in ("vfs", "vfsMeta"):
            base = self.cache_dir / sub
            if not base.exists():
                continue
            for root, _dirs, files in os.walk(base):
                for fname in files:
                    try:
                        total += (Path(root) / fname).stat().st_size
                    except OSError:
                        pass
        return total

    def clear_all_caches(self) -> None:
        """Clear local VFS cache for all Google Drive accounts."""
        for cfg in self.list_accounts():
            self.clear_cache(cfg)

    # ------------------------------------------------------------------
    # rclone.conf parsing
    # ------------------------------------------------------------------
    def list_all_remote_names(self) -> set[str]:
        if not self.rclone_conf.is_file():
            return set()
        parser = configparser.RawConfigParser()
        try:
            parser.read(self.rclone_conf, encoding="utf-8")
            return set(parser.sections())
        except Exception:
            return set()

    def list_drive_remotes(self) -> list[str]:
        if not self.rclone_conf.is_file():
            return []
        parser = configparser.RawConfigParser()
        try:
            parser.read(self.rclone_conf, encoding="utf-8")
        except Exception:
            return []
        remotes = []
        for section in parser.sections():
            if parser.get(section, "type", fallback="").strip() == "drive":
                remotes.append(section)
        return remotes

    # ------------------------------------------------------------------
    # Systemd unit parsing & generation
    # ------------------------------------------------------------------
    def _unit_path(self, cfg: AccountConfig) -> Path:
        return self.systemd_dir / cfg.service_name

    def parse_systemd_unit(self, remote_name: str) -> dict:
        """Extract mount path and rclone flags from an existing systemd user unit."""
        unit_path = self.systemd_dir / f"rclone-{remote_name}.service"
        info: dict = {"exists": False}
        if not unit_path.is_file():
            return info

        info["exists"] = True
        raw_lines = unit_path.read_text(encoding="utf-8").splitlines()
        joined_lines: list[str] = []
        buf = ""
        for line in raw_lines:
            stripped = line.strip()
            if stripped.endswith("\\"):
                buf += stripped[:-1] + " "
            else:
                joined_lines.append(buf + stripped)
                buf = ""
        if buf:
            joined_lines.append(buf)

        exec_start = ""
        for line in joined_lines:
            if line.startswith("ExecStart="):
                exec_start = line.split("=", 1)[1].strip()
                break

        if not exec_start:
            return info

        try:
            tokens = shlex.split(exec_start)
        except ValueError:
            tokens = exec_start.split()

        for idx, tok in enumerate(tokens):
            if tok == "mount" and idx + 2 < len(tokens):
                mount_arg = tokens[idx + 2].replace("%h", str(HOME))
                info["mount_path"] = mount_arg
                break

        flag_map = {
            "--vfs-cache-mode": "vfs_cache_mode",
            "--vfs-cache-max-size": "vfs_cache_max_size",
            "--vfs-cache-max-age": "vfs_cache_max_age",
            "--dir-cache-time": "dir_cache_time",
            "--poll-interval": "poll_interval",
            "--volname": "volname",
        }
        for idx, tok in enumerate(tokens):
            if tok in flag_map and idx + 1 < len(tokens):
                info[flag_map[tok]] = tokens[idx + 1]
            elif "=" in tok:
                k, v = tok.split("=", 1)
                if k in flag_map:
                    info[flag_map[k]] = v

        return info

    def render_systemd_unit(self, cfg: AccountConfig) -> str:
        rclone_bin = find_rclone_bin() or str(HOME / ".local" / "bin" / "rclone")
        fusermount_bin = find_fusermount_bin() or "/bin/fusermount3"
        mount_quoted = shlex.quote(cfg.mount_path)
        volname_quoted = shlex.quote(cfg.display_name)

        args = [
            shlex.quote(rclone_bin),
            "mount",
            shlex.quote(f"{cfg.remote_name}:"),
            mount_quoted,
            "--volname",
            volname_quoted,
            "--vfs-cache-mode",
            shlex.quote(cfg.vfs_cache_mode),
        ]
        if cfg.vfs_cache_mode != "off":
            args += [
                "--vfs-cache-max-size",
                shlex.quote(cfg.vfs_cache_max_size),
                "--vfs-cache-max-age",
                shlex.quote(cfg.vfs_cache_max_age),
                "--vfs-read-ahead",
                "64M",
            ]
        args += [
            "--dir-cache-time",
            shlex.quote(cfg.dir_cache_time),
            "--poll-interval",
            shlex.quote(cfg.poll_interval),
            "--vfs-refresh",
            "--vfs-fast-fingerprint",
            "--vfs-read-chunk-size",
            "16M",
            "--vfs-read-chunk-size-limit",
            "128M",
            "--buffer-size",
            "32M",
            "--attr-timeout",
            "15s",
            "--drive-pacer-min-sleep",
            "10ms",
            "--drive-pacer-burst",
            "200",
        ]

        exec_start = " ".join(args)
        return (
            "[Unit]\n"
            f"Description=Google Drive - {cfg.display_name} (rclone mount)\n"
            "After=network-online.target\n"
            "Wants=network-online.target\n\n"
            "[Service]\n"
            "Type=notify\n"
            f"ExecStartPre=/bin/mkdir -p {mount_quoted}\n"
            f"ExecStart={exec_start}\n"
            f"ExecStop={shlex.quote(fusermount_bin)} -uz {mount_quoted}\n"
            "Restart=on-failure\n"
            "RestartSec=10\n\n"
            "[Install]\n"
            "WantedBy=default.target\n"
        )

    # ------------------------------------------------------------------
    # GTK Bookmarks helpers
    # ------------------------------------------------------------------
    def _bookmark_uri(self, mount_path: str) -> str:
        return Path(mount_path).resolve().as_uri()

    def has_bookmark(self, mount_path: str) -> bool:
        if not self.bookmarks_path.is_file():
            return False
        uri = self._bookmark_uri(mount_path)
        for line in self.bookmarks_path.read_text(encoding="utf-8").splitlines():
            if line.strip().split(" ", 1)[0] == uri:
                return True
        return False

    def set_bookmark(self, mount_path: str, label: str, enabled: bool) -> None:
        self.bookmarks_path.parent.mkdir(parents=True, exist_ok=True)
        uri = self._bookmark_uri(mount_path)
        existing_lines: list[str] = []
        if self.bookmarks_path.is_file():
            existing_lines = self.bookmarks_path.read_text(encoding="utf-8").splitlines()

        filtered = [
            line for line in existing_lines if line.strip() and line.strip().split(" ", 1)[0] != uri
        ]
        if enabled:
            filtered.append(f"{uri} {label}")

        content = "\n".join(filtered) + ("\n" if filtered else "")
        self.bookmarks_path.write_text(content, encoding="utf-8")

    # ------------------------------------------------------------------
    # Systemd control
    # ------------------------------------------------------------------
    def _systemctl(self, *args: str, timeout: int = 45) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def _service_state(self, service_name: str) -> tuple[str, bool]:
        try:
            active_proc = self._systemctl("show", "-p", "ActiveState", "--value", service_name, timeout=5)
            state = active_proc.stdout.strip() or "inactive"
            enabled_proc = self._systemctl("is-enabled", service_name, timeout=5)
            is_enabled = enabled_proc.returncode == 0 and enabled_proc.stdout.strip() == "enabled"
            return state, is_enabled
        except Exception:
            return "unknown", False

    def list_accounts(self) -> list[AccountConfig]:
        """Return all Google Drive accounts with live mount/service status."""
        meta = self._load_meta().get("accounts", {})
        remotes = self.list_drive_remotes()
        accounts: list[AccountConfig] = []

        for remote in remotes:
            saved = meta.get(remote, {})
            unit_info = self.parse_systemd_unit(remote)

            default_display = (
                "Google Drive"
                if remote == "gdrive"
                else remote.replace("gdrive-", "").replace("-", " ").title()
            )
            display_name = saved.get("display_name") or unit_info.get("volname") or default_display
            mount_path = (
                unit_info.get("mount_path")
                or saved.get("mount_path")
                or default_mount_path_for(display_name, remote)
            )

            cfg = AccountConfig(
                remote_name=remote,
                display_name=display_name,
                mount_path=mount_path,
                vfs_cache_mode=unit_info.get("vfs_cache_mode", saved.get("vfs_cache_mode", "full")),
                vfs_cache_max_size=unit_info.get("vfs_cache_max_size", saved.get("vfs_cache_max_size", "2G")),
                vfs_cache_max_age=unit_info.get("vfs_cache_max_age", saved.get("vfs_cache_max_age", "24h")),
                dir_cache_time=unit_info.get("dir_cache_time", saved.get("dir_cache_time", "72h")),
                poll_interval=unit_info.get("poll_interval", saved.get("poll_interval", "1m")),
                show_bookmark=self.has_bookmark(mount_path),
            )

            if unit_info.get("exists"):
                active_state, is_enabled = self._service_state(cfg.service_name)
                cfg.auto_mount = is_enabled
                cfg.is_mounted = os.path.ismount(cfg.mount_path)
                cfg.service_active = active_state == "active"
                if active_state == "active" and cfg.is_mounted:
                    cfg.status = "mounted"
                elif active_state == "activating":
                    cfg.status = "starting"
                elif active_state == "failed":
                    cfg.status = "failed"
                else:
                    cfg.status = "stopped"
            else:
                cfg.auto_mount = saved.get("auto_mount", True)
                cfg.is_mounted = os.path.ismount(cfg.mount_path)
                cfg.status = "mounted" if cfg.is_mounted else "unconfigured"

            accounts.append(cfg)

        return accounts

    def get_quota_info(self, remote_name: str) -> Optional[QuotaInfo]:
        """Query Google Drive storage usage via `rclone about`."""
        rclone = find_rclone_bin()
        if not rclone:
            return None
        try:
            proc = subprocess.run(
                [rclone, "about", f"{remote_name}:", "--json"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode != 0:
                return None
            data = json.loads(proc.stdout)
            used = int(data.get("used") or 0)
            total = int(data.get("total") or 0)
            free = int(data.get("free") or max(0, total - used))
            return QuotaInfo(used=used, total=total, free=free)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Account lifecycle operations
    # ------------------------------------------------------------------
    def write_and_sync_service(
        self,
        cfg: AccountConfig,
        old_mount_path: Optional[str] = None,
        start_now: Optional[bool] = None,
    ) -> None:
        unit_file = self._unit_path(cfg)
        was_active = False
        if unit_file.is_file():
            state, _ = self._service_state(cfg.service_name)
            was_active = state in ("active", "activating")

        if old_mount_path and old_mount_path != cfg.mount_path:
            if was_active:
                self._systemctl("stop", cfg.service_name)
            if self.has_bookmark(old_mount_path):
                self.set_bookmark(old_mount_path, cfg.display_name, False)
            old_mp = Path(old_mount_path)
            if old_mp.is_dir() and not os.path.ismount(old_mp):
                try:
                    old_mp.rmdir()
                except OSError:
                    pass

        Path(cfg.mount_path).mkdir(parents=True, exist_ok=True)
        self.systemd_dir.mkdir(parents=True, exist_ok=True)
        unit_file.write_text(self.render_systemd_unit(cfg), encoding="utf-8")

        meta = self._load_meta()
        meta["accounts"][cfg.remote_name] = {
            "display_name": cfg.display_name,
            "mount_path": cfg.mount_path,
            "auto_mount": cfg.auto_mount,
            "vfs_cache_mode": cfg.vfs_cache_mode,
            "vfs_cache_max_size": cfg.vfs_cache_max_size,
            "vfs_cache_max_age": cfg.vfs_cache_max_age,
            "dir_cache_time": cfg.dir_cache_time,
            "poll_interval": cfg.poll_interval,
        }
        self._save_meta(meta)

        self.set_bookmark(cfg.mount_path, cfg.display_name, cfg.show_bookmark)

        self._systemctl("daemon-reload")
        if cfg.auto_mount:
            self._systemctl("enable", cfg.service_name)
        else:
            self._systemctl("disable", cfg.service_name)

        should_start = was_active if start_now is None else start_now
        if should_start:
            res = self._systemctl("restart", cfg.service_name, timeout=60)
            if res.returncode != 0:
                raise RuntimeError(res.stderr.strip() or f"Failed to start {cfg.service_name}")

    def mount_account(self, cfg: AccountConfig) -> None:
        if not self._unit_path(cfg).is_file():
            self.write_and_sync_service(cfg, start_now=True)
            return
        Path(cfg.mount_path).mkdir(parents=True, exist_ok=True)
        res = self._systemctl("start", cfg.service_name, timeout=60)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or f"Failed to mount {cfg.display_name}")

    def unmount_account(self, cfg: AccountConfig) -> None:
        if self._unit_path(cfg).is_file():
            res = self._systemctl("stop", cfg.service_name, timeout=30)
            if res.returncode != 0:
                raise RuntimeError(res.stderr.strip() or f"Failed to unmount {cfg.display_name}")
        elif os.path.ismount(cfg.mount_path):
            fuse = find_fusermount_bin()
            if fuse:
                subprocess.run([fuse, "-uz", cfg.mount_path], check=True, timeout=15)

    def restart_account(self, cfg: AccountConfig) -> None:
        if not self._unit_path(cfg).is_file():
            self.write_and_sync_service(cfg, start_now=True)
            return
        res = self._systemctl("restart", cfg.service_name, timeout=60)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or f"Failed to restart {cfg.display_name}")

    def clear_cache(self, cfg: AccountConfig) -> None:
        was_active = False
        if self._unit_path(cfg).is_file():
            state, _ = self._service_state(cfg.service_name)
            was_active = state == "active"
            if was_active:
                self._systemctl("stop", cfg.service_name, timeout=30)

        for sub in ("vfs", "vfsMeta"):
            target = self.cache_dir / sub / cfg.remote_name
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)

        if was_active:
            self._systemctl("start", cfg.service_name, timeout=60)

    def get_service_logs(self, cfg: AccountConfig, lines: int = 100) -> str:
        try:
            proc = subprocess.run(
                ["journalctl", "--user", "-u", cfg.service_name, "-n", str(lines), "--no-pager"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            return proc.stdout.strip() or proc.stderr.strip() or "No logs found yet."
        except Exception as exc:
            return f"Unable to read logs: {exc}"

    def remove_account(self, cfg: AccountConfig) -> None:
        unit_file = self._unit_path(cfg)
        if unit_file.is_file():
            self._systemctl("disable", "--now", cfg.service_name, timeout=30)
            unit_file.unlink(missing_ok=True)
            self._systemctl("daemon-reload")

        if self.has_bookmark(cfg.mount_path):
            self.set_bookmark(cfg.mount_path, cfg.display_name, False)

        rclone = find_rclone_bin()
        if rclone:
            res = subprocess.run(
                [rclone, "config", "delete", cfg.remote_name],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if res.returncode != 0:
                raise RuntimeError(res.stderr.strip() or "Failed to remove rclone remote")

        meta = self._load_meta()
        meta["accounts"].pop(cfg.remote_name, None)
        self._save_meta(meta)

        for sub in ("vfs", "vfsMeta"):
            target = self.cache_dir / sub / cfg.remote_name
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)

        mp = Path(cfg.mount_path)
        if mp.is_dir() and not os.path.ismount(mp):
            try:
                mp.rmdir()
            except OSError:
                pass

    def start_oauth_process(self, remote_name: str) -> subprocess.Popen:
        rclone = find_rclone_bin()
        if not rclone:
            raise RuntimeError("rclone is not installed. Click 'Install rclone' first.")
        return subprocess.Popen(
            [rclone, "config", "create", remote_name, "drive", "scope=drive"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

    @staticmethod
    def extract_auth_url(line: str) -> Optional[str]:
        match = re.search(r"(http://127\.0\.0\.1:\d+/auth\S+)", line)
        return match.group(1) if match else None

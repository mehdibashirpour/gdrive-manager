"""Unit tests for GDriveBackend."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from backend import (
    AccountConfig,
    GDriveBackend,
    QuotaInfo,
    default_mount_path_for,
    format_bytes,
    mount_path_for_display_name,
    slugify_remote,
    verify_sha256,
)


class BackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.backend = GDriveBackend(
            rclone_conf=self.root / "rclone.conf",
            systemd_dir=self.root / "systemd",
            settings_path=self.root / "settings.json",
            bookmarks_path=self.root / "bookmarks",
            cache_dir=self.root / "cache",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_slugify_remote(self) -> None:
        self.assertEqual(slugify_remote("Work Account"), "gdrive-work-account")
        self.assertEqual(slugify_remote("gdrive"), "gdrive")
        self.assertEqual(slugify_remote("Work", {"gdrive-work"}), "gdrive-work-2")
        self.assertEqual(slugify_remote("!!!"), "gdrive-account")

    def test_default_mount_path(self) -> None:
        self.assertEqual(
            default_mount_path_for("Personal", "gdrive", base_dir=self.root),
            str(self.root / "Personal"),
        )
        self.assertEqual(
            default_mount_path_for("Work", "gdrive-work", base_dir=self.root),
            str(self.root / "Work"),
        )
        # Non-empty local directory should not be shadowed
        existing = self.root / "Documents"
        existing.mkdir()
        (existing / "note.txt").write_text("keep", encoding="utf-8")
        self.assertEqual(
            mount_path_for_display_name("Documents", base_dir=self.root),
            str(self.root / "Documents (Google Drive)"),
        )

    def test_format_bytes(self) -> None:
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(1024), "1.0 KB")
        self.assertEqual(format_bytes(15 * 1024**3), "15.0 GB")

    def test_quota_info(self) -> None:
        q = QuotaInfo(used=3 * 1024**3, total=15 * 1024**3, free=12 * 1024**3)
        self.assertAlmostEqual(q.fraction, 0.2)
        self.assertEqual(q.percent, 20)
        self.assertIn("3.0 GB of 15.0 GB", q.label)

    def test_verify_sha256(self) -> None:
        sample = self.root / "rclone-test.zip"
        sample.write_bytes(b"hello rclone")
        digest = hashlib.sha256(b"hello rclone").hexdigest()
        manifest = f"deadbeef  other.zip\n{digest}  rclone-test.zip\n"
        self.assertTrue(verify_sha256(sample, manifest, "rclone-test.zip"))
        self.assertFalse(verify_sha256(sample, "000000  rclone-test.zip\n", "rclone-test.zip"))
        self.assertFalse(verify_sha256(sample, manifest, "missing.zip"))

    def test_list_drive_remotes_filters_non_drive(self) -> None:
        self.backend.rclone_conf.write_text(
            "[my-s3]\ntype = s3\n\n[gdrive]\ntype = drive\n\n[gdrive-work]\ntype = drive\n",
            encoding="utf-8",
        )
        self.assertEqual(self.backend.list_drive_remotes(), ["gdrive", "gdrive-work"])
        self.assertEqual(self.backend.list_all_remote_names(), {"my-s3", "gdrive", "gdrive-work"})

    def test_render_and_parse_systemd_unit(self) -> None:
        mount_dir = str(self.root / "GoogleDrive-Work")
        cfg = AccountConfig(
            remote_name="gdrive-work",
            display_name="Work Drive",
            mount_path=mount_dir,
            vfs_cache_mode="writes",
            vfs_cache_max_size="5G",
            poll_interval="5m",
        )
        unit_text = self.backend.render_systemd_unit(cfg)
        self.backend.systemd_dir.mkdir(parents=True, exist_ok=True)
        (self.backend.systemd_dir / cfg.service_name).write_text(unit_text, encoding="utf-8")

        parsed = self.backend.parse_systemd_unit("gdrive-work")
        self.assertTrue(parsed["exists"])
        self.assertEqual(parsed["mount_path"], mount_dir)
        self.assertEqual(parsed["volname"], "Work Drive")
        self.assertEqual(parsed["vfs_cache_mode"], "writes")
        self.assertEqual(parsed["vfs_cache_max_size"], "5G")
        self.assertEqual(parsed["poll_interval"], "5m")

    def test_bookmarks_add_remove(self) -> None:
        mp = self.root / "MyDrive"
        mp.mkdir()
        self.assertFalse(self.backend.has_bookmark(str(mp)))
        self.backend.set_bookmark(str(mp), "My Drive", True)
        self.assertTrue(self.backend.has_bookmark(str(mp)))
        self.backend.set_bookmark(str(mp), "My Drive", False)
        self.assertFalse(self.backend.has_bookmark(str(mp)))

    def test_extract_auth_url(self) -> None:
        line = "2026/12/23 14:17:50 NOTICE: If your browser doesn't open automatically go to the following link: http://127.0.0.1:53682/auth?state=abc123"
        self.assertEqual(
            GDriveBackend.extract_auth_url(line),
            "http://127.0.0.1:53682/auth?state=abc123",
        )

    def test_global_prefs_and_cache_size(self) -> None:
        defaults = self.backend.get_global_prefs()
        self.assertEqual(defaults["default_cache_mode"], "full")
        self.backend.save_global_prefs(
            {
                "default_mount_base": str(self.root / "Drives"),
                "default_cache_mode": "writes",
                "default_cache_size": "5G",
                "default_poll_interval": "5m",
            }
        )
        reloaded = self.backend.get_global_prefs()
        self.assertEqual(reloaded["default_cache_mode"], "writes")
        self.assertEqual(reloaded["default_cache_size"], "5G")

        vfs_file = self.backend.cache_dir / "vfs" / "gdrive" / "sample.bin"
        vfs_file.parent.mkdir(parents=True, exist_ok=True)
        vfs_file.write_bytes(b"x" * 2048)
        self.assertEqual(self.backend.get_total_cache_bytes(), 2048)


if __name__ == "__main__":
    unittest.main()

"""Native GTK4 / libadwaita UI for Google Drive Manager."""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from backend import (  # noqa: E402
    APP_ID,
    APP_NAME,
    APP_VERSION,
    CACHE_MODES,
    CACHE_SIZES,
    HOME,
    ISSUES_URL,
    POLL_INTERVALS,
    REPO_URL,
    AccountConfig,
    GDriveBackend,
    QuotaInfo,
    default_mount_path_for,
    format_bytes,
    is_distro_managed,
    mount_path_for_display_name,
    slugify_remote,
)

APP_DIR = Path(__file__).resolve().parent

APP_CSS = """
.kpi-card {
    background-color: @card_bg_color;
    border-radius: 14px;
    padding: 14px 16px;
    border: 1px solid alpha(currentColor, 0.08);
}

.kpi-icon-box {
    min-width: 36px;
    min-height: 36px;
    border-radius: 10px;
}

.kpi-green {
    background-color: alpha(#2ec27e, 0.16);
    color: #2ec27e;
}

.kpi-blue {
    background-color: alpha(#3584e4, 0.16);
    color: #3584e4;
}

.kpi-purple {
    background-color: alpha(#9141ac, 0.16);
    color: #c061cb;
}

.kpi-value {
    font-size: 18px;
    font-weight: 800;
}

.kpi-label {
    font-size: 11px;
    font-weight: 600;
    opacity: 0.68;
}

.drive-card {
    background-color: @card_bg_color;
    border-radius: 14px;
    border: 1px solid alpha(currentColor, 0.08);
    padding: 14px 16px;
    transition: border-color 180ms ease, background-color 180ms ease;
}

.drive-card:hover {
    border-color: alpha(@accent_bg_color, 0.42);
}

.account-icon-box {
    min-width: 46px;
    min-height: 46px;
    border-radius: 13px;
    background-color: alpha(currentColor, 0.07);
}

.account-icon-mounted {
    background-color: alpha(#2ec27e, 0.15);
    color: #2ec27e;
}

.account-icon-starting {
    background-color: alpha(#e5a50a, 0.16);
    color: #e5a50a;
}

.account-icon-failed {
    background-color: alpha(#e01b24, 0.16);
    color: #e01b24;
}

.status-pill {
    font-size: 11px;
    font-weight: 700;
    padding: 2px 9px;
    border-radius: 999px;
}

.status-mounted {
    background-color: alpha(#2ec27e, 0.18);
    color: #26a269;
}

.status-starting {
    background-color: alpha(#e5a50a, 0.20);
    color: #c68600;
}

.status-failed {
    background-color: alpha(#e01b24, 0.18);
    color: #e01b24;
}

.status-stopped {
    background-color: alpha(currentColor, 0.10);
    color: alpha(currentColor, 0.65);
}

.auto-pill {
    font-size: 10px;
    font-weight: 600;
    padding: 2px 7px;
    border-radius: 999px;
    background-color: alpha(@accent_bg_color, 0.15);
    color: @accent_color;
}

.remote-pill {
    font-size: 10px;
    font-family: monospace;
    padding: 2px 7px;
    border-radius: 6px;
    background-color: alpha(currentColor, 0.07);
    opacity: 0.78;
}

.quota-bar trough {
    min-height: 6px;
    border-radius: 999px;
    background-color: alpha(currentColor, 0.10);
}

.quota-bar progress {
    min-height: 6px;
    border-radius: 999px;
    background-color: #3584e4;
}

.quota-warn progress {
    background-color: #e5a50a;
}

.quota-crit progress {
    background-color: #e01b24;
}

.quota-label {
    font-size: 11px;
}

.path-label {
    font-size: 12px;
}

.log-view-frame {
    border-radius: 12px;
    border: 1px solid alpha(currentColor, 0.10);
    background-color: @view_bg_color;
}

.section-title {
    font-size: 15px;
    font-weight: 700;
}
"""


def find_app_icon_path() -> Optional[Path]:
    """Locate the custom app icon (PNG or SVG) from local repo or installed dir."""
    candidates = [
        APP_DIR / "assets" / "icon-256.png",
        APP_DIR / "icon.svg",
        HOME / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png",
        HOME / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def make_app_icon_image(size: int) -> Gtk.Image:
    """Create a Gtk.Image displaying our custom Google Drive Manager icon."""
    icon_path = find_app_icon_path()
    if icon_path is not None:
        try:
            texture = Gdk.Texture.new_from_filename(str(icon_path))
            img = Gtk.Image.new_from_paintable(texture)
            img.set_pixel_size(size)
            return img
        except Exception:
            pass
    img = Gtk.Image.new_from_icon_name(APP_ID)
    img.set_pixel_size(size)
    return img


def setup_theme_and_css() -> None:
    display = Gdk.Display.get_default()
    if not display:
        return

    provider = Gtk.CssProvider()
    provider.load_from_data(APP_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )

    icon_theme = Gtk.IconTheme.get_for_display(display)
    local_icons = HOME / ".local" / "share" / "icons"
    if local_icons.is_dir():
        icon_theme.add_search_path(str(local_icons))
    Gtk.Window.set_default_icon_name(APP_ID)


def short_path(path: str) -> str:
    home_str = str(HOME)
    if path == home_str:
        return "~"
    if path.startswith(home_str + os.sep):
        return "~" + path[len(home_str) :]
    return path


def open_in_files(path: str) -> None:
    subprocess.Popen(["xdg-open", path], start_new_session=True)


def copy_to_clipboard(text: str) -> None:
    display = Gdk.Display.get_default()
    if display:
        display.get_clipboard().set(text)


def run_async(
    fn: Callable[[], object],
    on_success: Callable[[object], None],
    on_error: Callable[[Exception], None],
) -> None:
    def worker() -> None:
        try:
            result = fn()
        except Exception as exc:
            GLib.idle_add(on_error, exc)
            return
        GLib.idle_add(on_success, result)

    threading.Thread(target=worker, daemon=True).start()


class LogsDialog(Adw.Dialog):
    def __init__(self, title: str, logs_text: str) -> None:
        super().__init__()
        self.set_title(title)
        self.set_content_width(720)
        self.set_content_height(480)
        self._logs_text = logs_text

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        copy_btn = Gtk.Button(label="Copy")
        copy_btn.connect("clicked", self._on_copy)
        header.pack_end(copy_btn)
        toolbar.add_top_bar(header)

        text_view = Gtk.TextView()
        text_view.set_editable(False)
        text_view.set_monospace(True)
        text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text_view.set_top_margin(14)
        text_view.set_bottom_margin(14)
        text_view.set_left_margin(14)
        text_view.set_right_margin(14)
        text_view.get_buffer().set_text(logs_text)

        scroller = Gtk.ScrolledWindow()
        scroller.set_child(text_view)
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)

        toolbar.set_content(scroller)
        self.set_child(toolbar)

    def _on_copy(self, btn: Gtk.Button) -> None:
        copy_to_clipboard(self._logs_text)
        btn.set_label("Copied")


class AddAccountDialog(Adw.Dialog):
    def __init__(
        self,
        backend: GDriveBackend,
        on_added: Callable[[str], None],
    ) -> None:
        super().__init__()
        self.backend = backend
        self.on_added = on_added
        self._existing_remotes = backend.list_all_remote_names()
        self._prefs = backend.get_global_prefs()
        self._mount_manually_edited = False
        self._remote_manually_edited = False
        self._oauth_proc: Optional[subprocess.Popen] = None
        self._cancelled = False

        self.set_title("Add Google Drive Account")
        self.set_content_width(500)
        self.set_content_height(520)
        self.connect("closed", self._on_dialog_closed)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.add_named(self._build_form_page(), "form")
        self.stack.add_named(self._build_auth_page(), "auth")

        toolbar.set_content(self.stack)
        self.set_child(toolbar)

    def _compute_mount_path(self, display_name: str, remote_name: str) -> str:
        base_dir = Path(os.path.expanduser(self._prefs.get("default_mount_base", str(HOME))))
        return default_mount_path_for(display_name, remote_name, base_dir=base_dir)

    def _build_form_page(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()

        group = Adw.PreferencesGroup(
            title="Account Details",
            description="Give this account a label. Once connected, it automatically appears in Ubuntu Files.",
        )

        default_label = "Personal" if "gdrive" not in self._existing_remotes else "Work"
        default_remote = (
            "gdrive"
            if "gdrive" not in self._existing_remotes
            else slugify_remote(default_label, self._existing_remotes)
        )
        default_mount = self._compute_mount_path(default_label, default_remote)

        self.name_row = Adw.EntryRow(title="Account Name")
        self.name_row.set_text(default_label)
        self.name_row.connect("changed", self._on_name_changed)
        group.add(self.name_row)

        self.mount_row = Adw.EntryRow(title="Mount Folder")
        self.mount_row.set_text(default_mount)
        self.mount_row.connect("changed", self._on_mount_changed)
        group.add(self.mount_row)

        self.remote_row = Adw.EntryRow(title="Remote ID")
        self.remote_row.set_text(default_remote)
        self.remote_row.connect("changed", self._on_remote_changed)
        group.add(self.remote_row)

        page.add(group)

        options_group = Adw.PreferencesGroup(title="Mount Options")

        self.auto_mount_row = Adw.SwitchRow(
            title="Auto-mount on login",
            subtitle="Starts automatically via a systemd user service",
        )
        self.auto_mount_row.set_active(True)
        options_group.add(self.auto_mount_row)

        self.cache_row = Adw.ComboRow(
            title="VFS Cache Mode",
            subtitle="Full caching provides the smoothest browsing and editing in Files",
        )
        self.cache_row.set_model(Gtk.StringList.new(CACHE_MODES))
        pref_mode = self._prefs.get("default_cache_mode", "full")
        self.cache_row.set_selected(CACHE_MODES.index(pref_mode) if pref_mode in CACHE_MODES else 0)
        options_group.add(self.cache_row)

        page.add(options_group)

        self.error_label = Gtk.Label()
        self.error_label.add_css_class("error")
        self.error_label.set_wrap(True)
        self.error_label.set_visible(False)

        self.connect_btn = Gtk.Button(label="Connect with Google")
        self.connect_btn.add_css_class("suggested-action")
        self.connect_btn.add_css_class("pill")
        self.connect_btn.set_halign(Gtk.Align.CENTER)
        self.connect_btn.connect("clicked", self._on_connect_clicked)

        action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        action_box.set_margin_top(6)
        action_box.set_margin_bottom(12)
        action_box.append(self.error_label)
        action_box.append(self.connect_btn)

        action_group = Adw.PreferencesGroup()
        action_group.add(action_box)
        page.add(action_group)

        return page

    def _build_auth_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(32)
        box.set_margin_bottom(32)
        box.set_margin_start(28)
        box.set_margin_end(28)

        box.append(make_app_icon_image(64))

        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(36, 36)
        box.append(self.spinner)

        self.auth_heading = Gtk.Label(label="Waiting for Google Sign-In...")
        self.auth_heading.add_css_class("title-2")
        box.append(self.auth_heading)

        self.auth_desc = Gtk.Label(
            label="Your browser should open automatically. Sign in to Google and click Allow to complete setup."
        )
        self.auth_desc.set_wrap(True)
        self.auth_desc.set_justify(Gtk.Justification.CENTER)
        self.auth_desc.add_css_class("dim-label")
        box.append(self.auth_desc)

        self.auth_link_btn = Gtk.LinkButton(
            uri="http://127.0.0.1:53682",
            label="Open Google Sign-In Page",
        )
        self.auth_link_btn.set_visible(False)
        box.append(self.auth_link_btn)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("pill")
        cancel_btn.set_halign(Gtk.Align.CENTER)
        cancel_btn.connect("clicked", self._on_cancel_auth)
        box.append(cancel_btn)

        return box

    def _on_name_changed(self, _row: Adw.EntryRow) -> None:
        name = self.name_row.get_text().strip()
        remote = slugify_remote(name, self._existing_remotes)
        if not self._remote_manually_edited:
            self.remote_row.handler_block_by_func(self._on_remote_changed)
            self.remote_row.set_text(remote)
            self.remote_row.handler_unblock_by_func(self._on_remote_changed)
        if not self._mount_manually_edited:
            mount_path = self._compute_mount_path(
                name or "Account",
                self.remote_row.get_text().strip() or remote,
            )
            self.mount_row.handler_block_by_func(self._on_mount_changed)
            self.mount_row.set_text(mount_path)
            self.mount_row.handler_unblock_by_func(self._on_mount_changed)

    def _on_mount_changed(self, _row: Adw.EntryRow) -> None:
        self._mount_manually_edited = True

    def _on_remote_changed(self, _row: Adw.EntryRow) -> None:
        self._remote_manually_edited = True

    def _show_form_error(self, message: str) -> None:
        self.error_label.set_text(message)
        self.error_label.set_visible(True)

    def _on_connect_clicked(self, _btn: Gtk.Button) -> None:
        display_name = self.name_row.get_text().strip()
        remote_name = self.remote_row.get_text().strip()
        mount_path = os.path.expanduser(self.mount_row.get_text().strip())

        if not display_name:
            self._show_form_error("Please enter an account name.")
            return
        if not remote_name or any(ch.isspace() for ch in remote_name):
            self._show_form_error("Remote ID cannot be empty or contain spaces.")
            return
        if remote_name in self._existing_remotes:
            self._show_form_error(f"Remote '{remote_name}' already exists. Choose another name.")
            return
        if not mount_path:
            self._show_form_error("Please choose a mount folder.")
            return

        self.error_label.set_visible(False)
        cfg = AccountConfig(
            remote_name=remote_name,
            display_name=display_name,
            mount_path=mount_path,
            auto_mount=self.auto_mount_row.get_active(),
            vfs_cache_mode=CACHE_MODES[self.cache_row.get_selected()],
            vfs_cache_max_size=self._prefs.get("default_cache_size", "2G"),
            poll_interval=self._prefs.get("default_poll_interval", "1m"),
            show_bookmark=False,
        )

        self._cancelled = False
        self.auth_link_btn.set_visible(False)
        self.auth_heading.set_text("Waiting for Google Sign-In...")
        self.auth_desc.set_text(
            "Your browser should open automatically. Sign in to Google and click Allow to complete setup."
        )
        self.spinner.start()
        self.stack.set_visible_child_name("auth")

        threading.Thread(target=self._run_oauth_flow, args=(cfg,), daemon=True).start()

    def _run_oauth_flow(self, cfg: AccountConfig) -> None:
        try:
            proc = self.backend.start_oauth_process(cfg.remote_name)
            self._oauth_proc = proc
            output_lines: list[str] = []

            assert proc.stdout is not None
            for line in proc.stdout:
                output_lines.append(line.strip())
                url = GDriveBackend.extract_auth_url(line)
                if url:
                    GLib.idle_add(self._set_auth_url, url)

            returncode = proc.wait()
            self._oauth_proc = None

            if self._cancelled:
                return

            if returncode != 0:
                tail = "\n".join(output_lines[-4:]) or "Authorization failed."
                GLib.idle_add(self._on_oauth_failed, tail)
                return

            GLib.idle_add(self._set_mounting_state)
            self.backend.write_and_sync_service(cfg, start_now=True)
            GLib.idle_add(self._on_oauth_succeeded, cfg.display_name)
        except Exception as exc:
            self._oauth_proc = None
            if not self._cancelled:
                GLib.idle_add(self._on_oauth_failed, str(exc))

    def _set_auth_url(self, url: str) -> None:
        self.auth_link_btn.set_uri(url)
        self.auth_link_btn.set_visible(True)

    def _set_mounting_state(self) -> None:
        self.auth_heading.set_text("Mounting Google Drive...")
        self.auth_desc.set_text("Authorized! Configuring auto-mount service and mounting folder...")
        self.auth_link_btn.set_visible(False)

    def _on_oauth_succeeded(self, display_name: str) -> None:
        self.spinner.stop()
        self.close()
        self.on_added(display_name)

    def _on_oauth_failed(self, message: str) -> None:
        self.spinner.stop()
        self.stack.set_visible_child_name("form")
        self._show_form_error(message)

    def _terminate_oauth(self) -> None:
        self._cancelled = True
        proc = self._oauth_proc
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        self._oauth_proc = None

    def _on_cancel_auth(self, _btn: Gtk.Button) -> None:
        self._terminate_oauth()
        self.spinner.stop()
        self.stack.set_visible_child_name("form")

    def _on_dialog_closed(self, _dialog: Adw.Dialog) -> None:
        self._terminate_oauth()


class AccountSettingsDialog(Adw.Dialog):
    def __init__(
        self,
        parent_window: Gtk.Window,
        backend: GDriveBackend,
        cfg: AccountConfig,
        on_changed: Callable[[str], None],
    ) -> None:
        super().__init__()
        self.parent_window = parent_window
        self.backend = backend
        self.cfg = cfg
        self.on_changed = on_changed

        self.set_title(f"{cfg.display_name} Settings")
        self.set_content_width(540)
        self.set_content_height(640)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        self.save_btn = Gtk.Button(label="Save")
        self.save_btn.add_css_class("suggested-action")
        self.save_btn.connect("clicked", self._on_save_clicked)
        header.pack_end(self.save_btn)
        toolbar.add_top_bar(header)

        self.status_banner = Adw.Banner()
        self.status_banner.set_revealed(False)
        toolbar.add_top_bar(self.status_banner)

        page = Adw.PreferencesPage()

        # General
        self._mount_manually_edited = False
        self._mount_base_dir = Path(cfg.mount_path).parent

        general_group = Adw.PreferencesGroup(
            title="General",
            description=(
                f"Remote: {cfg.remote_name}  •  Service: {cfg.service_name}\n"
                "Ubuntu Files names mounted drives after the mount folder—changing Display Name updates it automatically."
            ),
        )

        self.display_name_row = Adw.EntryRow(title="Display Name")
        self.display_name_row.set_text(cfg.display_name)
        self.display_name_row.connect("changed", self._on_display_name_changed)
        general_group.add(self.display_name_row)

        self.mount_path_row = Adw.EntryRow(title="Mount Folder")
        self.mount_path_row.set_text(cfg.mount_path)
        self.mount_path_row.connect("changed", self._on_mount_path_changed)
        browse_btn = Gtk.Button(icon_name="folder-open-symbolic")
        browse_btn.set_valign(Gtk.Align.CENTER)
        browse_btn.add_css_class("flat")
        browse_btn.set_tooltip_text("Browse folder")
        browse_btn.connect("clicked", self._on_browse_folder)
        self.mount_path_row.add_suffix(browse_btn)
        general_group.add(self.mount_path_row)

        self.auto_mount_row = Adw.SwitchRow(
            title="Auto-mount on login",
            subtitle="Automatically mount this drive when you sign in to Ubuntu",
        )
        self.auto_mount_row.set_active(cfg.auto_mount)
        general_group.add(self.auto_mount_row)

        self.bookmark_row = Adw.SwitchRow(
            title="Extra sidebar bookmark",
            subtitle="Off by default — Ubuntu Files already shows mounted drives automatically",
        )
        self.bookmark_row.set_active(cfg.show_bookmark)
        general_group.add(self.bookmark_row)

        page.add(general_group)

        # Performance & Cache
        perf_group = Adw.PreferencesGroup(title="Performance &amp; Cache")

        self.cache_mode_row = Adw.ComboRow(title="VFS Cache Mode")
        self.cache_mode_row.set_model(Gtk.StringList.new(CACHE_MODES))
        mode_idx = CACHE_MODES.index(cfg.vfs_cache_mode) if cfg.vfs_cache_mode in CACHE_MODES else 0
        self.cache_mode_row.set_selected(mode_idx)
        perf_group.add(self.cache_mode_row)

        self.cache_size_row = Adw.ComboRow(title="Max Cache Size")
        self.cache_size_row.set_model(Gtk.StringList.new(CACHE_SIZES))
        size_idx = CACHE_SIZES.index(cfg.vfs_cache_max_size) if cfg.vfs_cache_max_size in CACHE_SIZES else 2
        self.cache_size_row.set_selected(size_idx)
        perf_group.add(self.cache_size_row)

        self.poll_row = Adw.ComboRow(
            title="Change Poll Interval",
            subtitle="How often rclone checks Google Drive for remote changes",
        )
        self.poll_row.set_model(Gtk.StringList.new(POLL_INTERVALS))
        poll_idx = POLL_INTERVALS.index(cfg.poll_interval) if cfg.poll_interval in POLL_INTERVALS else 0
        self.poll_row.set_selected(poll_idx)
        perf_group.add(self.poll_row)

        page.add(perf_group)

        # Maintenance
        maint_group = Adw.PreferencesGroup(title="Maintenance")

        restart_row = Adw.ActionRow(
            title="Restart Mount",
            subtitle="Reconnect this Google Drive mount service",
        )
        restart_btn = Gtk.Button(label="Restart")
        restart_btn.set_valign(Gtk.Align.CENTER)
        restart_btn.connect("clicked", self._on_restart_clicked)
        restart_row.add_suffix(restart_btn)
        maint_group.add(restart_row)

        cache_clear_row = Adw.ActionRow(
            title="Clear Local VFS Cache",
            subtitle="Free disk space used by cached files for this account",
        )
        clear_btn = Gtk.Button(label="Clear")
        clear_btn.set_valign(Gtk.Align.CENTER)
        clear_btn.connect("clicked", self._on_clear_cache_clicked)
        cache_clear_row.add_suffix(clear_btn)
        maint_group.add(cache_clear_row)

        logs_row = Adw.ActionRow(
            title="Service Logs",
            subtitle=f"Inspect journalctl output for {cfg.service_name}",
        )
        logs_btn = Gtk.Button(label="View Logs")
        logs_btn.set_valign(Gtk.Align.CENTER)
        logs_btn.connect("clicked", self._on_logs_clicked)
        logs_row.add_suffix(logs_btn)
        maint_group.add(logs_row)

        page.add(maint_group)

        # Danger Zone
        danger_group = Adw.PreferencesGroup(title="Danger Zone")
        remove_row = Adw.ActionRow(
            title="Remove Account",
            subtitle="Disconnects Google Drive locally (your cloud files stay completely safe)",
        )
        remove_btn = Gtk.Button(label="Remove")
        remove_btn.add_css_class("destructive-action")
        remove_btn.set_valign(Gtk.Align.CENTER)
        remove_btn.connect("clicked", self._on_remove_clicked)
        remove_row.add_suffix(remove_btn)
        danger_group.add(remove_row)

        page.add(danger_group)

        toolbar.set_content(page)
        self.set_child(toolbar)

    def _set_busy(self, busy: bool, banner_text: str = "") -> None:
        self.save_btn.set_sensitive(not busy)
        if banner_text:
            self.status_banner.set_title(banner_text)
            self.status_banner.set_revealed(True)
        else:
            self.status_banner.set_revealed(False)

    def _on_display_name_changed(self, _row: Adw.EntryRow) -> None:
        if self._mount_manually_edited:
            return
        new_name = self.display_name_row.get_text().strip()
        if not new_name:
            return
        new_mount = mount_path_for_display_name(
            display_name=new_name,
            base_dir=self._mount_base_dir,
            fallback=self.cfg.remote_name,
            current_mount_path=self.cfg.mount_path,
        )
        self.mount_path_row.handler_block_by_func(self._on_mount_path_changed)
        self.mount_path_row.set_text(new_mount)
        self.mount_path_row.handler_unblock_by_func(self._on_mount_path_changed)

    def _on_mount_path_changed(self, _row: Adw.EntryRow) -> None:
        self._mount_manually_edited = True

    def _on_browse_folder(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Mount Folder")
        current = Path(os.path.expanduser(self.mount_path_row.get_text().strip() or str(HOME)))
        initial = current if current.is_dir() else HOME
        dialog.set_initial_folder(Gio.File.new_for_path(str(initial)))

        def on_selected(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                folder = dlg.select_folder_finish(res)
                if folder and folder.get_path():
                    self.mount_path_row.set_text(folder.get_path())
            except GLib.Error:
                pass

        dialog.select_folder(self.parent_window, None, on_selected)

    def _on_save_clicked(self, _btn: Gtk.Button) -> None:
        display_name = self.display_name_row.get_text().strip()
        mount_path = os.path.expanduser(self.mount_path_row.get_text().strip())
        if not display_name or not mount_path:
            self._set_busy(False, "Display name and mount folder cannot be empty.")
            return

        old_mount_path = self.cfg.mount_path
        updated = AccountConfig(
            remote_name=self.cfg.remote_name,
            display_name=display_name,
            mount_path=mount_path,
            auto_mount=self.auto_mount_row.get_active(),
            vfs_cache_mode=CACHE_MODES[self.cache_mode_row.get_selected()],
            vfs_cache_max_size=CACHE_SIZES[self.cache_size_row.get_selected()],
            vfs_cache_max_age=self.cfg.vfs_cache_max_age,
            dir_cache_time=self.cfg.dir_cache_time,
            poll_interval=POLL_INTERVALS[self.poll_row.get_selected()],
            show_bookmark=self.bookmark_row.get_active(),
        )

        self._set_busy(True, "Applying settings...")

        run_async(
            lambda: self.backend.write_and_sync_service(updated, old_mount_path=old_mount_path),
            lambda _r: (self.close(), self.on_changed(f"Saved settings for {updated.display_name}")),
            lambda exc: self._set_busy(False, f"Error: {exc}"),
        )

    def _on_restart_clicked(self, _btn: Gtk.Button) -> None:
        self._set_busy(True, "Restarting mount...")
        run_async(
            lambda: self.backend.restart_account(self.cfg),
            lambda _r: (self._set_busy(False), self.on_changed(f"Restarted {self.cfg.display_name}")),
            lambda exc: self._set_busy(False, f"Restart failed: {exc}"),
        )

    def _on_clear_cache_clicked(self, _btn: Gtk.Button) -> None:
        self._set_busy(True, "Clearing local cache...")
        run_async(
            lambda: self.backend.clear_cache(self.cfg),
            lambda _r: (self._set_busy(False), self.on_changed(f"Cleared cache for {self.cfg.display_name}")),
            lambda exc: self._set_busy(False, f"Clear cache failed: {exc}"),
        )

    def _on_logs_clicked(self, _btn: Gtk.Button) -> None:
        logs = self.backend.get_service_logs(self.cfg)
        dlg = LogsDialog(f"Logs — {self.cfg.display_name}", logs)
        dlg.present(self.parent_window)

    def _on_remove_clicked(self, _btn: Gtk.Button) -> None:
        alert = Adw.AlertDialog(
            heading=f"Remove {self.cfg.display_name}?",
            body=(
                f"This will unmount {short_path(self.cfg.mount_path)}, disable auto-mount, "
                f"and delete the '{self.cfg.remote_name}' remote from rclone.\n\n"
                "Your files in Google Drive will NOT be deleted."
            ),
        )
        alert.add_response("cancel", "Cancel")
        alert.add_response("remove", "Remove Account")
        alert.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        alert.set_default_response("cancel")
        alert.set_close_response("cancel")

        def on_response(_dlg: Adw.AlertDialog, response: str) -> None:
            if response != "remove":
                return
            self._set_busy(True, "Removing account...")
            run_async(
                lambda: self.backend.remove_account(self.cfg),
                lambda _r: (self.close(), self.on_changed(f"Removed {self.cfg.display_name}")),
                lambda exc: self._set_busy(False, f"Remove failed: {exc}"),
            )

        alert.connect("response", on_response)
        alert.present(self.parent_window)


class KpiCard(Gtk.Box):
    """Compact dashboard summary KPI card."""

    def __init__(self, title: str, icon_name: str, accent_css: str) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.add_css_class("kpi-card")
        self.set_hexpand(True)

        icon_box = Gtk.Box()
        icon_box.add_css_class("kpi-icon-box")
        icon_box.add_css_class(accent_css)
        icon_box.set_valign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(18)
        icon.set_hexpand(True)
        icon.set_vexpand(True)
        icon_box.append(icon)
        self.append(icon_box)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_valign(Gtk.Align.CENTER)
        text_box.set_hexpand(True)

        self.value_lbl = Gtk.Label(label="—")
        self.value_lbl.add_css_class("kpi-value")
        self.value_lbl.set_halign(Gtk.Align.START)
        self.value_lbl.set_ellipsize(3)
        text_box.append(self.value_lbl)

        title_lbl = Gtk.Label(label=title)
        title_lbl.add_css_class("kpi-label")
        title_lbl.set_halign(Gtk.Align.START)
        text_box.append(title_lbl)

        self.append(text_box)

    def set_value(self, text: str) -> None:
        self.value_lbl.set_text(text)


class DriveAccountCard(Gtk.Box):
    """Modern elevated card representing one mounted/configured Google Drive account."""

    def __init__(
        self,
        cfg: AccountConfig,
        on_toggle: Callable[[Gtk.Switch, bool, AccountConfig], bool],
        on_open_folder: Callable[[str], None],
        on_restart: Callable[[AccountConfig], None],
        on_open_settings: Callable[[AccountConfig], None],
        on_copy_path: Callable[[str], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.cfg = cfg
        self.add_css_class("drive-card")

        # Left icon container
        icon_box = Gtk.Box()
        icon_box.set_valign(Gtk.Align.CENTER)
        icon_box.set_halign(Gtk.Align.CENTER)
        icon_box.add_css_class("account-icon-box")
        if cfg.status == "mounted":
            icon_box.add_css_class("account-icon-mounted")
        elif cfg.status == "starting":
            icon_box.add_css_class("account-icon-starting")
        elif cfg.status == "failed":
            icon_box.add_css_class("account-icon-failed")

        icon = Gtk.Image.new_from_icon_name("drive-harddisk-symbolic")
        icon.set_pixel_size(22)
        icon.set_hexpand(True)
        icon.set_vexpand(True)
        icon_box.append(icon)
        self.append(icon_box)

        # Center info column
        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        info_box.set_hexpand(True)
        info_box.set_valign(Gtk.Align.CENTER)

        # Top row: Display Name + Status Pill + Auto + Remote badge
        top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=cfg.display_name)
        name_lbl.add_css_class("heading")
        name_lbl.set_halign(Gtk.Align.START)
        name_lbl.set_ellipsize(3)
        top_line.append(name_lbl)

        status_text, status_css = {
            "mounted": ("Mounted", "status-mounted"),
            "starting": ("Mounting...", "status-starting"),
            "failed": ("Error", "status-failed"),
            "unconfigured": ("Not Mounted", "status-stopped"),
        }.get(cfg.status, ("Stopped", "status-stopped"))

        pill = Gtk.Label(label=status_text)
        pill.add_css_class("status-pill")
        pill.add_css_class(status_css)
        pill.set_valign(Gtk.Align.CENTER)
        top_line.append(pill)

        if cfg.auto_mount:
            auto_pill = Gtk.Label(label="Auto")
            auto_pill.add_css_class("auto-pill")
            auto_pill.set_valign(Gtk.Align.CENTER)
            auto_pill.set_tooltip_text("Auto-mounts on login")
            top_line.append(auto_pill)

        remote_pill = Gtk.Label(label=cfg.remote_name)
        remote_pill.add_css_class("remote-pill")
        remote_pill.set_valign(Gtk.Align.CENTER)
        top_line.append(remote_pill)

        info_box.append(top_line)

        # Second row: Mount path + copy button
        path_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        path_lbl = Gtk.Label(label=short_path(cfg.mount_path))
        path_lbl.add_css_class("dim-label")
        path_lbl.add_css_class("path-label")
        path_lbl.set_halign(Gtk.Align.START)
        path_lbl.set_ellipsize(3)
        path_line.append(path_lbl)

        copy_path_btn = Gtk.Button(icon_name="edit-copy-symbolic")
        copy_path_btn.add_css_class("flat")
        copy_path_btn.add_css_class("circular")
        copy_path_btn.set_tooltip_text("Copy mount folder path")
        copy_path_btn.connect("clicked", lambda _b: on_copy_path(cfg.mount_path))
        path_line.append(copy_path_btn)
        info_box.append(path_line)

        # Third row: Storage quota progress bar
        self.quota_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        self.quota_box.set_margin_top(2)
        self.quota_box.set_visible(False)

        self.quota_bar = Gtk.ProgressBar()
        self.quota_bar.add_css_class("quota-bar")
        self.quota_box.append(self.quota_bar)

        self.quota_lbl = Gtk.Label()
        self.quota_lbl.add_css_class("dim-label")
        self.quota_lbl.add_css_class("quota-label")
        self.quota_lbl.set_halign(Gtk.Align.START)
        self.quota_box.append(self.quota_lbl)

        info_box.append(self.quota_box)
        self.append(info_box)

        # Right controls column
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        controls.set_valign(Gtk.Align.CENTER)

        open_btn = Gtk.Button()
        open_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        open_box.append(Gtk.Image.new_from_icon_name("folder-open-symbolic"))
        open_box.append(Gtk.Label(label="Open"))
        open_btn.set_child(open_box)
        open_btn.set_tooltip_text("Open in Ubuntu Files")
        open_btn.set_sensitive(cfg.status == "mounted")
        open_btn.connect("clicked", lambda _b: on_open_folder(cfg.mount_path))
        controls.append(open_btn)

        restart_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        restart_btn.add_css_class("flat")
        restart_btn.set_tooltip_text("Restart mount")
        restart_btn.set_sensitive(cfg.status in ("mounted", "failed"))
        restart_btn.connect("clicked", lambda _b: on_restart(cfg))
        controls.append(restart_btn)

        settings_btn = Gtk.Button(icon_name="emblem-system-symbolic")
        settings_btn.add_css_class("flat")
        settings_btn.set_tooltip_text("Account settings")
        settings_btn.connect("clicked", lambda _b: on_open_settings(cfg))
        controls.append(settings_btn)

        switch = Gtk.Switch()
        switch.set_valign(Gtk.Align.CENTER)
        switch.set_active(cfg.status in ("mounted", "starting"))
        switch.set_tooltip_text("Mount or unmount this Google Drive")
        switch.connect("state-set", on_toggle, cfg)
        controls.append(switch)

        self.append(controls)

    def set_quota(self, quota: QuotaInfo) -> None:
        free_str = f" • {format_bytes(quota.free)} free" if quota.total > 0 else ""
        self.quota_lbl.set_text(f"{quota.label}{free_str}")
        if quota.total > 0:
            self.quota_bar.set_fraction(quota.fraction)
            self.quota_bar.set_visible(True)
            if quota.fraction >= 0.92:
                self.quota_bar.add_css_class("quota-crit")
            elif quota.fraction >= 0.80:
                self.quota_bar.add_css_class("quota-warn")
        else:
            self.quota_bar.set_visible(False)
        self.quota_box.set_visible(True)


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, backend: GDriveBackend) -> None:
        super().__init__(application=app, title=APP_NAME)
        self.backend = backend
        self.set_default_size(820, 640)
        self._accounts: list[AccountConfig] = []
        self._cards_by_remote: dict[str, DriveAccountCard] = {}
        self._quotas_by_remote: dict[str, QuotaInfo] = {}
        self._installing_rclone = False
        self._loading_prefs = False

        toolbar = Adw.ToolbarView()

        # HeaderBar with ViewSwitcher
        header = Adw.HeaderBar()
        self.view_stack = Adw.ViewStack()

        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self.view_stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        # Left header buttons: Refresh + Search toggle
        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Refresh all (Ctrl+R)")
        refresh_btn.connect("clicked", lambda _b: self.refresh_all())
        header.pack_start(refresh_btn)

        self.search_toggle = Gtk.ToggleButton(icon_name="system-search-symbolic")
        self.search_toggle.set_tooltip_text("Search accounts (Ctrl+F)")
        header.pack_start(self.search_toggle)

        # Right header buttons: Primary menu + Add Account
        menu = Gio.Menu()
        if not is_distro_managed():
            menu.append("Install / Update rclone", "app.install-rclone")
        menu.append("Open rclone Config Folder", "app.open-config")
        menu.append("About Google Drive Manager", "app.about")
        menu.append("Quit", "app.quit")

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        menu_btn.set_tooltip_text("Main Menu")
        header.pack_end(menu_btn)

        self.add_btn = Gtk.Button()
        add_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        add_box.append(Gtk.Image.new_from_icon_name("list-add-symbolic"))
        add_box.append(Gtk.Label(label="Add Account"))
        self.add_btn.set_child(add_box)
        self.add_btn.add_css_class("suggested-action")
        self.add_btn.set_tooltip_text("Add Google Drive Account (Ctrl+N)")
        self.add_btn.connect("clicked", lambda _b: self.open_add_dialog())
        header.pack_end(self.add_btn)

        toolbar.add_top_bar(header)

        # Dependency banner
        self.dep_banner = Adw.Banner()
        self.dep_banner.set_revealed(False)
        self.dep_banner.connect("button-clicked", lambda _b: self.install_rclone_async())
        toolbar.add_top_bar(self.dep_banner)

        # Search bar
        self.search_entry = Gtk.SearchEntry(placeholder_text="Filter accounts by name, remote, or mount path...")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _e: self._render_cards())

        search_clamp = Adw.Clamp(maximum_size=560)
        search_clamp.set_child(self.search_entry)

        self.search_bar = Gtk.SearchBar()
        self.search_bar.set_child(search_clamp)
        self.search_bar.connect_entry(self.search_entry)
        self.search_bar.set_key_capture_widget(self)
        self.search_toggle.bind_property(
            "active",
            self.search_bar,
            "search-mode-enabled",
            2,  # GObject.BindingFlags.BIDIRECTIONAL
        )
        toolbar.add_top_bar(self.search_bar)

        # Build the 3 tabs
        drives_page = self._build_drives_tab()
        settings_page = self._build_settings_tab()
        logs_page = self._build_logs_tab()

        self.view_stack.add_titled_with_icon(drives_page, "drives", "Drives", "drive-harddisk-symbolic")
        self.view_stack.add_titled_with_icon(settings_page, "settings", "Settings", "emblem-system-symbolic")
        self.view_stack.add_titled_with_icon(logs_page, "logs", "Logs", "utilities-terminal-symbolic")
        self.view_stack.connect("notify::visible-child-name", self._on_tab_changed)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.view_stack)
        toolbar.set_content(self.toast_overlay)

        # Bottom view switcher bar for narrow windows
        switcher_bar = Adw.ViewSwitcherBar()
        switcher_bar.set_stack(self.view_stack)
        toolbar.add_bottom_bar(switcher_bar)

        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 600sp"))
        bp.add_setter(switcher_bar, "reveal", True)
        bp.add_setter(header, "title-widget", Adw.WindowTitle(title=APP_NAME))
        self.add_breakpoint(bp)

        self.set_content(toolbar)
        self.refresh_all()

    # ------------------------------------------------------------------
    # Tab 1: Drives Dashboard
    # ------------------------------------------------------------------
    def _build_drives_tab(self) -> Gtk.Widget:
        self.drives_stack = Gtk.Stack()
        self.drives_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        # Empty state hero with our custom app icon
        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        empty_box.set_valign(Gtk.Align.CENTER)
        empty_box.set_halign(Gtk.Align.CENTER)
        empty_box.set_margin_top(40)
        empty_box.set_margin_bottom(40)
        empty_box.set_margin_start(32)
        empty_box.set_margin_end(32)

        empty_box.append(make_app_icon_image(104))

        hero_title = Gtk.Label(label="Connect Your Google Drive")
        hero_title.add_css_class("title-1")
        empty_box.append(hero_title)

        hero_desc = Gtk.Label(
            label=(
                "Mount one or multiple Google Drive accounts directly in Ubuntu Files\n"
                "with automatic login mounting and fast local VFS caching."
            )
        )
        hero_desc.set_justify(Gtk.Justification.CENTER)
        hero_desc.set_wrap(True)
        hero_desc.add_css_class("dim-label")
        empty_box.append(hero_desc)

        cta_btn = Gtk.Button(label="Connect Google Drive")
        cta_btn.add_css_class("suggested-action")
        cta_btn.add_css_class("pill")
        cta_btn.set_halign(Gtk.Align.CENTER)
        cta_btn.set_margin_top(6)
        cta_btn.connect("clicked", lambda _b: self.open_add_dialog())
        empty_box.append(cta_btn)

        self.drives_stack.add_named(empty_box, "empty")

        # Populated dashboard
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp(maximum_size=760)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        # KPI Summary Strip
        kpi_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        kpi_box.set_homogeneous(True)
        self.kpi_mounts = KpiCard("Active Mounts", "drive-harddisk-symbolic", "kpi-green")
        self.kpi_storage = KpiCard("Cloud Storage Used", "folder-remote-symbolic", "kpi-blue")
        self.kpi_auto = KpiCard("Auto-Mount Enabled", "emblem-synchronizing-symbolic", "kpi-purple")
        kpi_box.append(self.kpi_mounts)
        kpi_box.append(self.kpi_storage)
        kpi_box.append(self.kpi_auto)
        content.append(kpi_box)

        # Section header + batch actions
        sec_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sec_title = Gtk.Label(label="Connected Accounts")
        sec_title.add_css_class("section-title")
        sec_title.set_halign(Gtk.Align.START)
        sec_title.set_hexpand(True)
        sec_header.append(sec_title)

        self.mount_all_btn = Gtk.Button(label="Mount All")
        self.mount_all_btn.add_css_class("flat")
        self.mount_all_btn.connect("clicked", lambda _b: self._batch_mount(True))
        sec_header.append(self.mount_all_btn)

        self.unmount_all_btn = Gtk.Button(label="Unmount All")
        self.unmount_all_btn.add_css_class("flat")
        self.unmount_all_btn.connect("clicked", lambda _b: self._batch_mount(False))
        sec_header.append(self.unmount_all_btn)

        content.append(sec_header)

        # Cards container
        self.cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        content.append(self.cards_box)

        # Hint footer
        hint_lbl = Gtk.Label(
            label="Tip: Mounted drives appear automatically in the Ubuntu Files sidebar with an eject button."
        )
        hint_lbl.add_css_class("dim-label")
        hint_lbl.add_css_class("caption")
        hint_lbl.set_halign(Gtk.Align.START)
        hint_lbl.set_wrap(True)
        content.append(hint_lbl)

        clamp.set_child(content)
        scroller.set_child(clamp)
        self.drives_stack.add_named(scroller, "list")

        return self.drives_stack

    # ------------------------------------------------------------------
    # Tab 2: Global Settings & System Tools
    # ------------------------------------------------------------------
    def _build_settings_tab(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()

        # Defaults for new accounts
        defaults_group = Adw.PreferencesGroup(
            title="Defaults for New Accounts",
            description="Applied automatically when you connect a new Google Drive account.",
        )

        self.pref_mount_base_row = Adw.EntryRow(title="Default Parent Folder")
        browse_base_btn = Gtk.Button(icon_name="folder-open-symbolic")
        browse_base_btn.set_valign(Gtk.Align.CENTER)
        browse_base_btn.add_css_class("flat")
        browse_base_btn.set_tooltip_text("Choose default parent folder")
        browse_base_btn.connect("clicked", self._on_browse_default_base)
        self.pref_mount_base_row.add_suffix(browse_base_btn)
        self.pref_mount_base_row.connect("apply", lambda _r: self._save_global_prefs())
        self.pref_mount_base_row.set_show_apply_button(True)
        defaults_group.add(self.pref_mount_base_row)

        self.pref_cache_mode_row = Adw.ComboRow(title="Default VFS Cache Mode")
        self.pref_cache_mode_row.set_model(Gtk.StringList.new(CACHE_MODES))
        self.pref_cache_mode_row.connect("notify::selected", lambda _r, _p: self._save_global_prefs())
        defaults_group.add(self.pref_cache_mode_row)

        self.pref_cache_size_row = Adw.ComboRow(title="Default Max Cache Size")
        self.pref_cache_size_row.set_model(Gtk.StringList.new(CACHE_SIZES))
        self.pref_cache_size_row.connect("notify::selected", lambda _r, _p: self._save_global_prefs())
        defaults_group.add(self.pref_cache_size_row)

        self.pref_poll_row = Adw.ComboRow(title="Default Change Poll Interval")
        self.pref_poll_row.set_model(Gtk.StringList.new(POLL_INTERVALS))
        self.pref_poll_row.connect("notify::selected", lambda _r, _p: self._save_global_prefs())
        defaults_group.add(self.pref_poll_row)

        page.add(defaults_group)

        # Engine & Tools
        engine_group = Adw.PreferencesGroup(title="Engine &amp; System")

        self.rclone_row = Adw.ActionRow(title="rclone")
        self.rclone_row.add_prefix(Gtk.Image.new_from_icon_name("utilities-terminal-symbolic"))
        self.update_rclone_btn = Gtk.Button(label="Update")
        self.update_rclone_btn.set_valign(Gtk.Align.CENTER)
        self.update_rclone_btn.connect("clicked", lambda _b: self.install_rclone_async())
        self.update_rclone_btn.set_visible(not is_distro_managed())
        self.rclone_row.add_suffix(self.update_rclone_btn)
        engine_group.add(self.rclone_row)

        self.fuse_row = Adw.ActionRow(title="FUSE (fusermount3)")
        self.fuse_row.add_prefix(Gtk.Image.new_from_icon_name("drive-harddisk-symbolic"))
        engine_group.add(self.fuse_row)

        page.add(engine_group)

        # Storage & Paths
        files_group = Adw.PreferencesGroup(title="Cache &amp; Configuration Files")

        self.total_cache_row = Adw.ActionRow(title="Local VFS Cache", subtitle="Calculating...")
        self.total_cache_row.add_prefix(Gtk.Image.new_from_icon_name("drive-multidisk-symbolic"))
        clear_all_btn = Gtk.Button(label="Clear All")
        clear_all_btn.set_valign(Gtk.Align.CENTER)
        clear_all_btn.connect("clicked", self._on_clear_all_caches)
        self.total_cache_row.add_suffix(clear_all_btn)
        files_group.add(self.total_cache_row)

        cfg_row = Adw.ActionRow(
            title="rclone Configuration",
            subtitle=short_path(str(self.backend.rclone_conf)),
        )
        cfg_row.add_prefix(Gtk.Image.new_from_icon_name("document-properties-symbolic"))
        open_cfg_btn = Gtk.Button(label="Open Folder")
        open_cfg_btn.set_valign(Gtk.Align.CENTER)
        open_cfg_btn.connect("clicked", lambda _b: self.open_config_folder())
        cfg_row.add_suffix(open_cfg_btn)
        files_group.add(cfg_row)

        unit_row = Adw.ActionRow(
            title="systemd User Services",
            subtitle=short_path(str(self.backend.systemd_dir)),
        )
        unit_row.add_prefix(Gtk.Image.new_from_icon_name("system-run-symbolic"))
        open_units_btn = Gtk.Button(label="Open Folder")
        open_units_btn.set_valign(Gtk.Align.CENTER)
        open_units_btn.connect("clicked", lambda _b: self._open_systemd_dir())
        unit_row.add_suffix(open_units_btn)
        files_group.add(unit_row)

        page.add(files_group)
        return page

    # ------------------------------------------------------------------
    # Tab 3: Live Logs Viewer
    # ------------------------------------------------------------------
    def _build_logs_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(18)
        box.set_margin_end(18)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        lbl = Gtk.Label(label="Account:")
        lbl.add_css_class("heading")
        controls.append(lbl)

        self.log_account_model = Gtk.StringList.new([])
        self.log_dropdown = Gtk.DropDown(model=self.log_account_model)
        self.log_dropdown.set_hexpand(True)
        self.log_dropdown.connect("notify::selected", lambda _d, _p: self._load_selected_logs())
        controls.append(self.log_dropdown)

        refresh_logs_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_logs_btn.set_tooltip_text("Reload logs")
        refresh_logs_btn.connect("clicked", lambda _b: self._load_selected_logs())
        controls.append(refresh_logs_btn)

        copy_logs_btn = Gtk.Button(label="Copy Logs")
        copy_logs_btn.connect("clicked", self._on_copy_tab_logs)
        controls.append(copy_logs_btn)

        box.append(controls)

        self.log_text_view = Gtk.TextView()
        self.log_text_view.set_editable(False)
        self.log_text_view.set_monospace(True)
        self.log_text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.log_text_view.set_top_margin(12)
        self.log_text_view.set_bottom_margin(12)
        self.log_text_view.set_left_margin(12)
        self.log_text_view.set_right_margin(12)

        scroller = Gtk.ScrolledWindow()
        scroller.add_css_class("log-view-frame")
        scroller.set_vexpand(True)
        scroller.set_hexpand(True)
        scroller.set_child(self.log_text_view)
        box.append(scroller)

        return box

    # ------------------------------------------------------------------
    # Data Loading & Rendering
    # ------------------------------------------------------------------
    def show_toast(self, message: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast(title=message, timeout=3))

    def open_config_folder(self) -> None:
        self.backend.rclone_conf.parent.mkdir(parents=True, exist_ok=True)
        open_in_files(str(self.backend.rclone_conf.parent))

    def _open_systemd_dir(self) -> None:
        self.backend.systemd_dir.mkdir(parents=True, exist_ok=True)
        open_in_files(str(self.backend.systemd_dir))

    def _load_global_prefs_ui(self) -> None:
        self._loading_prefs = True
        try:
            prefs = self.backend.get_global_prefs()
            self.pref_mount_base_row.set_text(prefs["default_mount_base"])
            cm = prefs["default_cache_mode"]
            self.pref_cache_mode_row.set_selected(CACHE_MODES.index(cm) if cm in CACHE_MODES else 0)
            cs = prefs["default_cache_size"]
            self.pref_cache_size_row.set_selected(CACHE_SIZES.index(cs) if cs in CACHE_SIZES else 2)
            pi = prefs["default_poll_interval"]
            self.pref_poll_row.set_selected(POLL_INTERVALS.index(pi) if pi in POLL_INTERVALS else 0)
        finally:
            self._loading_prefs = False

    def _save_global_prefs(self) -> None:
        if self._loading_prefs:
            return
        prefs = {
            "default_mount_base": os.path.expanduser(
                self.pref_mount_base_row.get_text().strip() or str(HOME)
            ),
            "default_cache_mode": CACHE_MODES[self.pref_cache_mode_row.get_selected()],
            "default_cache_size": CACHE_SIZES[self.pref_cache_size_row.get_selected()],
            "default_poll_interval": POLL_INTERVALS[self.pref_poll_row.get_selected()],
        }
        self.backend.save_global_prefs(prefs)
        self.show_toast("Default settings saved")

    def _on_browse_default_base(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Default Mount Parent Folder")
        current = Path(os.path.expanduser(self.pref_mount_base_row.get_text().strip() or str(HOME)))
        dialog.set_initial_folder(Gio.File.new_for_path(str(current if current.is_dir() else HOME)))

        def on_selected(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                folder = dlg.select_folder_finish(res)
                if folder and folder.get_path():
                    self.pref_mount_base_row.set_text(folder.get_path())
                    self._save_global_prefs()
            except GLib.Error:
                pass

        dialog.select_folder(self, None, on_selected)

    def _on_tab_changed(self, _stack: Adw.ViewStack, _param: object) -> None:
        name = self.view_stack.get_visible_child_name()
        if name == "logs":
            self._load_selected_logs()
        elif name == "settings":
            self._refresh_cache_size_async()

    def _refresh_cache_size_async(self) -> None:
        run_async(
            self.backend.get_total_cache_bytes,
            lambda b: self.total_cache_row.set_subtitle(f"{format_bytes(int(b))} used on disk"),
            lambda _e: self.total_cache_row.set_subtitle("Unavailable"),
        )

    def _on_clear_all_caches(self, _btn: Gtk.Button) -> None:
        self.show_toast("Clearing local caches...")
        run_async(
            self.backend.clear_all_caches,
            lambda _r: (self._refresh_cache_size_async(), self.show_toast("Cleared all local VFS caches")),
            lambda exc: self.show_toast(f"Failed: {exc}"),
        )

    def _load_selected_logs(self) -> None:
        idx = self.log_dropdown.get_selected()
        if not self._accounts or idx == Gtk.INVALID_LIST_POSITION or idx >= len(self._accounts):
            self.log_text_view.get_buffer().set_text("No Google Drive accounts configured yet.")
            return
        cfg = self._accounts[idx]
        self.log_text_view.get_buffer().set_text(f"Loading logs for {cfg.service_name}...")
        run_async(
            lambda: self.backend.get_service_logs(cfg, lines=120),
            lambda txt: self.log_text_view.get_buffer().set_text(str(txt)),
            lambda exc: self.log_text_view.get_buffer().set_text(f"Error: {exc}"),
        )

    def _on_copy_tab_logs(self, _btn: Gtk.Button) -> None:
        buf = self.log_text_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        copy_to_clipboard(text)
        self.show_toast("Logs copied to clipboard")

    def install_rclone_async(self) -> None:
        if self._installing_rclone:
            return
        self._installing_rclone = True
        self.update_rclone_btn.set_sensitive(False)
        self.dep_banner.set_button_label("Installing...")
        self.show_toast("Downloading and verifying latest rclone...")

        def on_progress(msg: str) -> None:
            GLib.idle_add(self.dep_banner.set_title, msg)

        def on_done(ver: object) -> None:
            self._installing_rclone = False
            self.update_rclone_btn.set_sensitive(True)
            self.refresh_all(f"Installed rclone {ver} (SHA256 verified)")

        def on_err(exc: Exception) -> None:
            self._installing_rclone = False
            self.update_rclone_btn.set_sensitive(True)
            self.dep_banner.set_button_label("Install rclone")
            self.refresh_all(f"rclone install failed: {exc}")

        run_async(
            lambda: self.backend.install_or_update_rclone(on_progress=on_progress),
            on_done,
            on_err,
        )

    def refresh_all(self, toast_msg: Optional[str] = None) -> None:
        if toast_msg:
            self.show_toast(toast_msg)

        self._load_global_prefs_ui()
        self._refresh_cache_size_async()

        rclone_ok, rclone_info = self.backend.get_rclone_version()
        fuse_ok, fuse_info = self.backend.get_fuse_status()

        self.rclone_row.set_subtitle(GLib.markup_escape_text(rclone_info))
        self.update_rclone_btn.set_label("Update" if rclone_ok else "Install")
        self.fuse_row.set_subtitle(GLib.markup_escape_text(fuse_info))
        self.add_btn.set_sensitive(rclone_ok and fuse_ok)

        if not rclone_ok:
            if is_distro_managed():
                self.dep_banner.set_title("rclone is missing — install via: sudo apt install rclone")
                self.dep_banner.set_button_label("")
            else:
                self.dep_banner.set_title("rclone is not installed yet — required to connect Google Drive.")
                self.dep_banner.set_button_label("Install rclone")
            self.dep_banner.set_revealed(True)
        elif not fuse_ok:
            self.dep_banner.set_title("FUSE (fusermount3) is missing — install via: sudo apt install fuse3")
            self.dep_banner.set_button_label("")
            self.dep_banner.set_revealed(True)
        else:
            self.dep_banner.set_revealed(False)

        self._accounts = self.backend.list_accounts()
        self._quotas_by_remote.clear()

        # Sync Logs tab dropdown
        self.log_account_model = Gtk.StringList.new(
            [f"{a.display_name} ({a.remote_name})" for a in self._accounts]
        )
        self.log_dropdown.set_model(self.log_account_model)
        if self._accounts:
            self.log_dropdown.set_selected(0)

        if not self._accounts:
            self.drives_stack.set_visible_child_name("empty")
            return

        self.drives_stack.set_visible_child_name("list")
        self._update_kpis()
        self._render_cards()

        for cfg in self._accounts:
            if cfg.status == "mounted":
                self._fetch_quota_async(cfg.remote_name)

        if self.view_stack.get_visible_child_name() == "logs":
            self._load_selected_logs()

    def _update_kpis(self) -> None:
        total = len(self._accounts)
        mounted = sum(1 for a in self._accounts if a.status == "mounted")
        auto_cnt = sum(1 for a in self._accounts if a.auto_mount)

        self.kpi_mounts.set_value(f"{mounted} / {total}")
        self.kpi_auto.set_value(f"{auto_cnt} Enabled")

        self.mount_all_btn.set_visible(total >= 2 and mounted < total)
        self.unmount_all_btn.set_visible(total >= 2 and mounted > 0)

        if self._quotas_by_remote:
            used_sum = sum(q.used for q in self._quotas_by_remote.values())
            total_sum = sum(q.total for q in self._quotas_by_remote.values())
            if total_sum > 0:
                self.kpi_storage.set_value(f"{format_bytes(used_sum)} / {format_bytes(total_sum)}")
            else:
                self.kpi_storage.set_value(format_bytes(used_sum))
        else:
            self.kpi_storage.set_value("Loading..." if mounted > 0 else "—")

    def _render_cards(self) -> None:
        child = self.cards_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.cards_box.remove(child)
            child = nxt
        self._cards_by_remote.clear()

        query = self.search_entry.get_text().strip().lower()
        shown = 0
        for cfg in self._accounts:
            haystack = f"{cfg.display_name} {cfg.remote_name} {cfg.mount_path}".lower()
            if query and query not in haystack:
                continue

            card = DriveAccountCard(
                cfg=cfg,
                on_toggle=self._on_toggle_mount,
                on_open_folder=open_in_files,
                on_restart=self._on_quick_restart,
                on_open_settings=self._on_open_settings,
                on_copy_path=self._on_copy_mount_path,
            )
            if cfg.remote_name in self._quotas_by_remote:
                card.set_quota(self._quotas_by_remote[cfg.remote_name])
            self.cards_box.append(card)
            self._cards_by_remote[cfg.remote_name] = card
            shown += 1

        if shown == 0 and query:
            no_match = Gtk.Label(label=f'No accounts matching "{query}"')
            no_match.add_css_class("dim-label")
            no_match.set_margin_top(24)
            self.cards_box.append(no_match)

    def _fetch_quota_async(self, remote_name: str) -> None:
        def on_quota(quota: object) -> None:
            if not isinstance(quota, QuotaInfo):
                return
            self._quotas_by_remote[remote_name] = quota
            card = self._cards_by_remote.get(remote_name)
            if card:
                card.set_quota(quota)
            self._update_kpis()

        run_async(
            lambda: self.backend.get_quota_info(remote_name),
            on_quota,
            lambda _e: None,
        )

    def _batch_mount(self, mount: bool) -> None:
        targets = [
            a for a in self._accounts if (a.status != "mounted" if mount else a.status == "mounted")
        ]
        if not targets:
            return
        verb = "Mounting" if mount else "Unmounting"
        self.show_toast(f"{verb} {len(targets)} drive(s)...")

        def work() -> None:
            for cfg in targets:
                if mount:
                    self.backend.mount_account(cfg)
                else:
                    self.backend.unmount_account(cfg)

        done_verb = "Mounted" if mount else "Unmounted"
        run_async(
            work,
            lambda _r: self.refresh_all(f"{done_verb} {len(targets)} drive(s)"),
            lambda exc: self.refresh_all(f"Error: {exc}"),
        )

    def _on_copy_mount_path(self, mount_path: str) -> None:
        copy_to_clipboard(mount_path)
        self.show_toast(f"Copied {short_path(mount_path)}")

    def _on_quick_restart(self, cfg: AccountConfig) -> None:
        self.show_toast(f"Restarting {cfg.display_name}...")
        run_async(
            lambda: self.backend.restart_account(cfg),
            lambda _r: self.refresh_all(f"Restarted {cfg.display_name}"),
            lambda exc: self.refresh_all(f"Restart failed: {exc}"),
        )

    def _on_toggle_mount(self, switch: Gtk.Switch, state: bool, cfg: AccountConfig) -> bool:
        switch.set_sensitive(False)
        action_word = "Mounting" if state else "Unmounting"
        self.show_toast(f"{action_word} {cfg.display_name}...")

        def work() -> None:
            if state:
                self.backend.mount_account(cfg)
            else:
                self.backend.unmount_account(cfg)

        run_async(
            work,
            lambda _r: self.refresh_all(f"{'Mounted' if state else 'Unmounted'} {cfg.display_name}"),
            lambda exc: self.refresh_all(f"Error: {exc}"),
        )
        return True

    def _on_open_settings(self, cfg: AccountConfig) -> None:
        dlg = AccountSettingsDialog(
            parent_window=self,
            backend=self.backend,
            cfg=cfg,
            on_changed=lambda msg: self.refresh_all(msg),
        )
        dlg.present(self)

    def toggle_search(self) -> None:
        self.search_bar.set_search_mode(not self.search_bar.get_search_mode())

    def open_add_dialog(self) -> None:
        rclone_ok, _ = self.backend.get_rclone_version()
        if not rclone_ok:
            self.show_toast("Please install rclone first using the banner above.")
            return
        dlg = AddAccountDialog(
            backend=self.backend,
            on_added=lambda name: self.refresh_all(f"Connected and mounted {name}"),
        )
        dlg.present(self)


class GDriveManagerApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID)
        self.backend = GDriveBackend()
        self.win: Optional[MainWindow] = None
        self._setup_actions()

    def _setup_actions(self) -> None:
        actions = [
            ("add-account", self._on_add_account, ["<Primary>n"]),
            ("refresh", self._on_refresh, ["<Primary>r"]),
            ("search", self._on_search, ["<Primary>f"]),
            ("install-rclone", self._on_install_rclone, None),
            ("open-config", self._on_open_config, None),
            ("about", self._on_about, None),
            ("quit", self._on_quit, ["<Primary>q"]),
        ]
        for name, handler, accels in actions:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            self.add_action(action)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        setup_theme_and_css()

    def do_activate(self) -> None:
        if not self.win:
            self.win = MainWindow(self, self.backend)
        self.win.present()

    def _on_add_account(self, _a: Gio.SimpleAction, _p: object) -> None:
        if self.win:
            self.win.open_add_dialog()

    def _on_refresh(self, _a: Gio.SimpleAction, _p: object) -> None:
        if self.win:
            self.win.refresh_all("Refreshed accounts")

    def _on_search(self, _a: Gio.SimpleAction, _p: object) -> None:
        if self.win:
            self.win.toggle_search()

    def _on_install_rclone(self, _a: Gio.SimpleAction, _p: object) -> None:
        if self.win:
            self.win.install_rclone_async()

    def _on_open_config(self, _a: Gio.SimpleAction, _p: object) -> None:
        if self.win:
            self.win.open_config_folder()

    def _on_about(self, _a: Gio.SimpleAction, _p: object) -> None:
        if not self.win:
            return
        about = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=APP_VERSION,
            developer_name="Mehdi Bashirpour",
            website=REPO_URL,
            issue_url=ISSUES_URL,
            license_type=Gtk.License.MIT_X11,
            comments=(
                "Native GTK4 &amp; libadwaita manager for connecting multiple Google Drive "
                "accounts to Ubuntu Files using rclone and systemd user mounts."
            ),
        )
        about.present(self.win)

    def _on_quit(self, _a: Gio.SimpleAction, _p: object) -> None:
        self.quit()

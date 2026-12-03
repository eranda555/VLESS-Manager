import json
import os
import sys
from dataclasses import replace
from datetime import datetime
from functools import partial
from pathlib import Path

# Use X11/XCB to avoid the previous Qt Wayland compatibility issue.
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PySide6.QtCore import QThread, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStyle,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from activity import ActivityLog, MAX_ENTRIES
from app_pages import ProfileEditor, SettingsPage
from connection_check import check_connection, operate_vpn
from profile_store import ProfileStore, normalize_profile
from profiles import ProfileError, format_link, parse_link, profile_identity, read_link_file
from settings import AppSettings, SettingsStore, checked_settings
from theme import STYLE
from vpn_system import ACTIVE_CONFIG, HELPER, OperationError, request_operation
from xray_config import (
    BASE_CONFIG, XRAY_BINARY,
    ConfigurationError,
    build_config,
    export_config,
    preview_config,
    redact_text,
    validate_config,
    write_private_text,
)


class TaskThread(QThread):
    """Run blocking operations away from Qt widgets and return a sanitized result."""
    def __init__(self, task, parent):
        super().__init__(parent)
        self.task = task
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self.task()
        except (ConfigurationError, OperationError, ProfileError) as error:
            self.error = str(error)
        except Exception:
            self.error = "The operation stopped unexpectedly."


def label(text="", kind=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if kind:
        widget.setProperty("kind", kind)
    return widget


def card():
    panel = QFrame()
    panel.setProperty("kind", "card")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(18, 14, 18, 14)
    layout.setSpacing(8)
    return panel, layout


def button(text, callback, primary=False):
    widget = QPushButton(text)
    widget.clicked.connect(lambda checked=False: callback())
    if primary:
        widget.setProperty("kind", "primary")
    return widget


def scroll_page():
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    contents = QWidget()
    scroll.setWidget(contents)
    layout = QVBoxLayout(contents)
    layout.setContentsMargins(0, 14, 3, 0)
    layout.setSpacing(12)
    return scroll, layout


def set_tone(widget, tone):
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class VlessManager(QMainWindow):
    def __init__(self, store=None):
        super().__init__()
        self.setWindowTitle("VLESS VPN Manager")
        self.setMinimumSize(660, 510)
        self.resize(840, 610)
        self.setStyleSheet(STYLE)

        self.profile = None
        self.profile_key = None
        self.saved_profiles = {}
        self.generated_config = None
        self.validated_config = None
        self.worker = None
        self.last_connection = None
        self.network_checked_at = None
        self.close_after_task = False
        self.store = store if store is not None else ProfileStore()
        self.history = ActivityLog(self.store)
        self.settings_store = SettingsStore(self.store)
        settings_error = ""
        try:
            self.settings = self.settings_store.load()
        except ProfileError as error:
            self.settings = AppSettings()
            settings_error = str(error)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.periodic_refresh)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(label("VLESS VPN Manager", "title"))

        self.tabs = QTabWidget()
        self.tabs.addTab(self.dashboard_page(), "Dashboard")
        self.tabs.addTab(self.profiles_page(), "Profiles")
        self.tabs.addTab(self.configuration_page(), "Configuration")
        self.tabs.addTab(self.activity_page(), "Activity")
        self.preferences = SettingsPage(self.settings)
        self.preferences.submitted.connect(self.save_settings)
        self.tabs.addTab(self.preferences, "Settings")
        layout.addWidget(self.tabs)
        self.activity.setPlainText("\n".join(self.history.recent()))
        self.activity_warning.setText(self.history.error)
        self.configure_settings()
        if settings_error:
            self.report(self.preferences.status, settings_error, "error")

        try:
            self.saved_profiles = self.store.load()
        except ProfileError as error:
            self.report(self.profile_status, str(error), "error")
        self.populate_profiles()
        self.update_controls()
        if self.settings.check_on_start:
            QTimer.singleShot(0, self.check_status)

    def dashboard_page(self):
        page, layout = scroll_page()
        panel, content = card()
        header = QHBoxLayout()
        header.addWidget(label("VPN service", "heading"))
        header.addStretch()
        self.service_badge = label("Not checked")
        self.service_badge.setObjectName("serviceBadge")
        set_tone(self.service_badge, "neutral")
        header.addWidget(self.service_badge)
        content.addLayout(header)
        self.service_detail = label(self.settings.service, "muted")
        self.service_detail.setWordWrap(True)
        content.addWidget(self.service_detail)
        self.active_profile = label("", "muted")
        self.active_profile.setWordWrap(True)
        content.addWidget(self.active_profile)

        self.service_actions = QGridLayout()
        self.service_action_columns = 0
        self.connect_button = button("Connect VPN", partial(self.run_service_action, "start"), primary=True)
        self.disconnect_button = button("Disconnect VPN", partial(self.run_service_action, "stop"))
        self.restart_button = button("Restart VPN", partial(self.run_service_action, "restart"))
        self.status_button = button("Check Status", self.check_status)
        self.service_buttons = (
            self.connect_button, self.disconnect_button, self.restart_button, self.status_button
        )
        for action, icon, fallback in zip(self.service_buttons, (
            "media-playback-start", "media-playback-stop", "view-refresh", "dialog-information",
        ), (
            QStyle.StandardPixmap.SP_MediaPlay, QStyle.StandardPixmap.SP_MediaStop,
            QStyle.StandardPixmap.SP_BrowserReload, QStyle.StandardPixmap.SP_MessageBoxInformation,
        ), strict=True):
            action.setIcon(QIcon.fromTheme(icon, self.style().standardIcon(fallback)))
        self.reflow_service_actions(self.width())
        content.addLayout(self.service_actions)
        self.service_status = label()
        self.service_status.setWordWrap(True)
        content.addWidget(self.service_status)
        self.dashboard_progress = QProgressBar()
        self.dashboard_progress.setAccessibleName("Checking VPN status")
        self.dashboard_progress.setTextVisible(False)
        self.dashboard_progress.setRange(0, 0)
        content.addWidget(self.dashboard_progress)
        layout.addWidget(panel)

        panel, content = card()
        content.addWidget(label("Connection information", "heading"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(12)
        self.tun_value = label("Not checked", "value")
        self.internet_value = label("Not checked", "value")
        self.ip_value = label("Not checked", "value")
        self.checked_value = label("Not checked", "value")
        self.interface_title = label(f"TUN interface · {self.settings.interface}", "muted")
        for index, (name, value) in enumerate((
            (self.interface_title, self.tun_value), (label("Internet", "muted"), self.internet_value),
            (label("Public IP", "muted"), self.ip_value), (label("Last connection check", "muted"), self.checked_value),
        )):
            row, column = divmod(index, 2)
            grid.addWidget(name, 2 * row, column)
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(value, 2 * row + 1, column)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        content.addLayout(grid)
        self.network_detail = label("", "muted")
        self.network_detail.setWordWrap(True)
        content.addWidget(self.network_detail)
        self.ip_button = button("Check My IP", lambda checked=False: self.check_status(True))
        content.addWidget(self.ip_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(panel)
        layout.addStretch()
        return page

    def reflow_service_actions(self, width):
        columns = 2 if width < 760 else 4
        if columns == self.service_action_columns:
            return
        self.service_actions.setColumnStretch(self.service_action_columns, 0)
        self.service_action_columns = columns
        for index, action in enumerate(self.service_buttons):
            self.service_actions.removeWidget(action)
            self.service_actions.addWidget(action, index // columns, index % columns)
        self.service_actions.setColumnStretch(columns, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "service_actions"):
            self.reflow_service_actions(event.size().width())

    def profiles_page(self):
        page, layout = scroll_page()
        panel, content = card()
        content.addWidget(label("Import VLESS link", "heading"))
        content.addWidget(label("Supported links use TCP, TLS, and encryption=none.", "muted"))
        row = QHBoxLayout()
        self.link_input = QLineEdit()
        self.link_input.setPlaceholderText("Paste your VLESS link")
        self.link_input.setAccessibleName("VLESS link")
        self.link_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.link_input.returnPressed.connect(self.import_link)
        row.addWidget(self.link_input, stretch=1)
        self.import_button = button("Import Link", self.import_link, primary=True)
        row.addWidget(self.import_button)
        self.import_file_button = button("Import File", self.import_profile_file)
        row.addWidget(self.import_file_button)
        content.addLayout(row)
        self.profile_status = label()
        self.profile_status.setWordWrap(True)
        content.addWidget(self.profile_status)
        layout.addWidget(panel)

        panels = QHBoxLayout()
        panels.setSpacing(12)
        panel, content = card()
        content.addWidget(label("Saved profiles", "heading"))
        self.profile_list = QListWidget()
        self.profile_list.setMinimumHeight(110)
        self.profile_list.currentItemChanged.connect(self.profile_selected)
        content.addWidget(self.profile_list)
        actions = QHBoxLayout()
        self.rename_button = button("Rename", self.rename_profile)
        self.delete_button = button("Delete", self.delete_profile)
        actions.addWidget(self.rename_button)
        actions.addWidget(self.delete_button)
        content.addLayout(actions)
        self.duplicate_button = button("Duplicate Profile", self.duplicate_profile)
        content.addWidget(self.duplicate_button)
        panels.addWidget(panel, stretch=2)

        panel, content = card()
        content.addWidget(label("Profile details", "heading"))
        fields = QFormLayout()
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(4)
        self.profile_fields = {}
        for key, caption in (
            ("name", "Name"), ("server", "Server address"), ("port", "Port"), ("sni", "TLS SNI"),
            ("network", "Transport"), ("fingerprint", "TLS fingerprint"),
            ("alpn", "ALPN"), ("imported_at", "Imported"),
        ):
            value = label("—")
            value.setWordWrap(True)
            self.profile_fields[key] = value
            fields.addRow(label(caption, "muted"), value)
        content.addLayout(fields)
        content.addStretch()
        self.save_profile_button = button("Save Profile", self.save_profile)
        self.edit_profile_button = button("Edit Profile", self.edit_profile)
        self.export_profile_button = button("Export Profile", self.export_profile)
        profile_actions = QGridLayout()
        profile_actions.addWidget(self.save_profile_button, 0, 0)
        profile_actions.addWidget(self.edit_profile_button, 0, 1)
        profile_actions.addWidget(self.export_profile_button, 1, 0, 1, 2)
        content.addLayout(profile_actions)
        panels.addWidget(panel, stretch=3)
        layout.addLayout(panels)
        layout.addStretch()
        return page

    def configuration_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 16, 3, 0)
        panel, content = card()
        content.addWidget(label("Xray configuration", "heading"))
        self.config_profile = label("Select or import a profile.", "muted")
        self.config_profile.setWordWrap(True)
        content.addWidget(self.config_profile)
        self.config_location = label("", "muted")
        self.config_location.setWordWrap(True)
        self.config_location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        content.addWidget(self.config_location)
        actions = QGridLayout()
        self.generate_button = button("Generate Configuration", self.generate_config)
        self.validate_button = button("Validate Configuration", self.start_validation)
        self.save_config_button = button("Save JSON", self.save_config)
        self.apply_button = button("Apply Configuration", self.apply_config, primary=True)
        for index, action in enumerate((
            self.generate_button, self.validate_button, self.save_config_button, self.apply_button,
        )):
            actions.addWidget(action, index // 2, index % 2)
        content.addLayout(actions)
        backups = QHBoxLayout()
        self.backup_history_button = button("Load Backups", self.load_backups)
        self.backup_list = QComboBox()
        self.backup_list.setAccessibleName("Configuration backup history")
        self.backup_list.setPlaceholderText("Choose a backup")
        self.backup_list.currentIndexChanged.connect(self.update_controls)
        self.restore_button = button("Restore Backup", self.restore_backup)
        backups.addWidget(self.backup_history_button)
        backups.addWidget(self.backup_list, 1)
        backups.addWidget(self.restore_button)
        content.addLayout(backups)
        self.validation_status = label()
        self.validation_status.setWordWrap(True)
        content.addWidget(self.validation_status)
        content.addWidget(label("JSON preview hides credentials. Exported JSON includes them.", "muted"))
        self.config_output = QPlainTextEdit()
        self.config_output.setObjectName("jsonPreview")
        self.config_output.setAccessibleName("Generated JSON preview")
        self.config_output.setReadOnly(True)
        self.config_output.setPlaceholderText("Generate or validate to see the configuration here.")
        self.config_output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        content.addWidget(self.config_output, stretch=1)
        layout.addWidget(panel)
        return page

    def activity_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 16, 3, 0)
        panel, content = card()
        content.addWidget(label("Application activity", "heading"))
        self.clear_activity_button = button("Clear Activity", self.clear_activity)
        content.addWidget(self.clear_activity_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.activity_warning = label("", "muted")
        self.activity_warning.setWordWrap(True)
        content.addWidget(self.activity_warning)
        self.activity = QPlainTextEdit()
        self.activity.setReadOnly(True)
        self.activity.setMaximumBlockCount(MAX_ENTRIES)
        self.activity.setPlaceholderText("Validation, service operations, and connection checks appear here.")
        content.addWidget(self.activity)
        layout.addWidget(panel)
        return page

    def populate_profiles(self):
        self.profile_list.blockSignals(True)
        self.profile_list.clear()
        for key, profile in self.saved_profiles.items():
            item = QListWidgetItem(redact_text(profile["name"]))
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.profile_list.addItem(item)
            if key == self.profile_key:
                self.profile_list.setCurrentItem(item)
        self.profile_list.blockSignals(False)

    def profile_selected(self, item, _previous):
        if item is not None:
            key = item.data(Qt.ItemDataRole.UserRole)
            self.select_profile(self.saved_profiles[key], key)
            self.report(self.profile_status, "Saved profile selected.")

    def select_profile(self, profile, key=None):
        self.profile, self.profile_key = profile, key
        self.generated_config = self.validated_config = None
        self.config_output.clear()
        self.validation_status.clear()
        name = redact_text(profile["name"]) if profile else "Select or import a profile."
        self.config_profile.setText(name)
        details = {}
        if profile:
            imported = datetime.fromisoformat(profile["imported_at"]).astimezone()
            details = {
                **profile,
                "port": str(profile["port"]),
                "sni": profile["sni"] or profile["server"],
                "network": "TCP · TLS",
                "fingerprint": profile["fingerprint"] or "Default",
                "alpn": profile["alpn"].replace(",", ", ") or "Default",
                "imported_at": imported.strftime("%d %b %Y, %H:%M"),
            }
        for field, widget in self.profile_fields.items():
            widget.setText(redact_text(details.get(field, "—")))
        self.update_controls()

    def import_link(self):
        self.import_profile_text(self.link_input.text())

    def import_profile_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import VLESS Profile", "", "Text files (*.txt);;All files (*)")
        if not path:
            return
        try:
            self.import_profile_text(read_link_file(Path(path)))
        except ProfileError as error:
            self.report(self.profile_status, str(error), "error")

    def import_profile_text(self, link):
        if self.worker is not None:
            return
        try:
            profile = parse_link(link)
        except ProfileError as error:
            self.validated_config = None
            self.update_controls()
            self.report(self.profile_status, f"Import failed. {error}", "error")
            return
        self.link_input.clear()
        identity = profile_identity(profile)
        for key, existing in self.saved_profiles.items():
            if profile_identity(existing) == identity:
                self.select_profile(existing, key)
                self.populate_profiles()
                self.report(self.profile_status, "These settings are already saved. The existing profile is selected.")
                return
        self.select_profile(profile)
        self.populate_profiles()
        self.report(self.profile_status, "Profile imported. Save it to use it again.", "success")

    def save_profile(self):
        if self.profile is not None:
            self.store_profile(self.profile, "Profile saved.")

    def store_profile(self, profile, message):
        try:
            key, self.saved_profiles = self.store.save(profile, self.profile_key)
        except ProfileError as error:
            self.report(self.profile_status, str(error), "error")
            return False
        self.profile, self.profile_key = self.saved_profiles[key], key
        self.profile_fields["name"].setText(redact_text(self.profile["name"]))
        self.config_profile.setText(redact_text(self.profile["name"]))
        self.populate_profiles()
        self.update_controls()
        self.report(self.profile_status, message, "success")
        return True

    def rename_profile(self):
        name, confirmed = QInputDialog.getText(
            self, "Rename profile", "New name", text=redact_text(self.profile["name"])
        )
        if confirmed:
            self.store_profile({**self.profile, "name": name}, "Profile renamed.")

    def edit_profile(self):
        if self.profile is None:
            return
        editor = ProfileEditor(self.profile, self)
        if not editor.exec():
            return
        try:
            profile = normalize_profile(editor.values())
        except ProfileError as error:
            self.report(self.profile_status, str(error), "error")
            return
        if self.profile_key is None:
            self.select_profile(profile)
            self.report(self.profile_status, "Profile draft edited. Save it to keep the changes.", "success")
            return
        if self.store_profile(profile, "Profile edited."):
            self.select_profile(self.profile, self.profile_key)

    def duplicate_profile(self):
        try:
            key, self.saved_profiles = self.store.duplicate(self.profile_key)
        except ProfileError as error:
            self.report(self.profile_status, str(error), "error")
            return
        self.select_profile(self.saved_profiles[key], key)
        self.populate_profiles()
        self.report(self.profile_status, "Profile duplicated.", "success")

    def export_profile(self):
        if not self.profile or not self.confirm(
            "Export the profile?", "The exported text contains the full VLESS link and its credential."
        ):
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export VLESS Profile", "vless-profile.txt", "Text files (*.txt)")
        if not path:
            return
        try:
            destination = Path(path)
            if destination.resolve() == ACTIVE_CONFIG:
                raise ConfigurationError("Choose a separate file for the exported profile.")
            write_private_text(format_link(self.profile) + "\n", destination)
        except (ConfigurationError, OSError, ProfileError):
            self.report(self.profile_status, "Could not export the profile to the selected file.", "error")
            return
        self.report(self.profile_status, "Profile exported with owner-only permissions.", "success")

    def delete_profile(self):
        if not self.confirm("Delete saved profile?", "Remove the selected profile from local storage?"):
            return
        try:
            self.saved_profiles = self.store.delete(self.profile_key)
        except ProfileError as error:
            self.report(self.profile_status, str(error), "error")
            return
        self.select_profile(None)
        self.populate_profiles()
        self.report(self.profile_status, "Profile deleted.", "success")

    def display_config(self, config):
        self.generated_config = config
        self.config_output.setPlainText(json.dumps(preview_config(config), indent=4))

    def generate_config(self):
        if self.profile is None or self.worker is not None:
            return
        self.validated_config = self.generated_config = None
        self.config_output.clear()
        options = {}
        if self.settings.config_path != str(ACTIVE_CONFIG):
            options["template"] = self.settings.config_path
        self.start_task(
            partial(build_config, self.profile.copy(), **options), self.validation_status,
            "Generating the complete TUN configuration…", self.generation_finished,
        )

    def generation_finished(self, config):
        if config != self.validated_config:
            self.validated_config = None
        self.display_config(config)
        self.report(self.validation_status, "Complete TUN configuration generated.", "success")

    def start_validation(self):
        if self.profile is None or self.worker is not None:
            return
        self.validated_config = None
        options = {}
        if self.settings.config_path != str(ACTIVE_CONFIG):
            options["template"] = self.settings.config_path
        if self.settings.xray_binary != XRAY_BINARY:
            options["xray_binary"] = self.settings.xray_binary
        self.start_task(
            partial(validate_config, self.profile.copy(), **options), self.validation_status,
            "Validating configuration with Xray…", self.validation_finished,
        )

    def validation_finished(self, config):
        self.display_config(config)
        self.validated_config = config
        self.report(self.validation_status, "Validation succeeded. Xray accepted the configuration.", "success")

    def save_config(self):
        if self.generated_config is None:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save Xray Configuration", "vless-config.json", "JSON Files (*.json)"
        )
        if not file_path:
            return
        path = Path(file_path)
        try:
            if path.resolve() == ACTIVE_CONFIG:
                raise ConfigurationError("Use Apply Configuration to update the system VPN.")
            export_config(self.generated_config, path)
        except (OSError, ConfigurationError) as error:
            message = str(error) if isinstance(error, ConfigurationError) else "Could not access the selected location."
            self.report(self.validation_status, message, "error")
            return
        self.report(self.validation_status, "Configuration saved with owner-only permissions.", "success")

    def apply_config(self):
        if self.worker is not None or self.validated_config is None or not self.settings.uses_system_target:
            return
        if not self.confirm(
            "Apply to the system VPN?",
            f"Apply the validated settings for {redact_text(self.profile['name'])}? "
            "The app will back up the active configuration and restart xray-tun.service.",
        ):
            return
        options = self.connection_options()
        self.start_task(
            partial(operate_vpn, "apply", self.profile.copy(), **options), self.validation_status,
            "Applying configuration and checking the VPN…",
            partial(self.operation_finished, self.validation_status, action="apply"),
        )

    def load_backups(self):
        if not self.settings.uses_system_target:
            return
        self.backup_list.clear()
        self.start_task(
            partial(request_operation, "backups"), self.validation_status,
            "Requesting configuration backup history…", self.backups_loaded,
        )

    def backups_loaded(self, backups):
        self.backup_list.addItems(backups)
        self.backup_list.setCurrentIndex(-1)
        message = f"Loaded {len(backups)} configuration backups." if backups else "No configuration backups found."
        self.report(self.validation_status, message, "success")

    def restore_backup(self):
        name = self.backup_list.currentText()
        if self.worker is not None or not name or not self.settings.uses_system_target:
            return
        if not self.confirm(
            "Restore configuration backup?",
            f"Restore {name}? The app will validate this backup, save the current configuration and restart Xray.",
        ):
            return
        self.start_task(
            partial(operate_vpn, "restore", backup=name, **self.connection_options()), self.validation_status,
            "Restoring the backup and checking the VPN…",
            partial(self.operation_finished, self.validation_status, action="restore"),
        )

    def confirm(self, title, text):
        dialog = QMessageBox(
            QMessageBox.Icon.Question, title, text,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self,
        )
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return dialog.exec() == QMessageBox.StandardButton.Yes

    def run_service_action(self, action):
        if not self.settings.uses_system_target:
            return
        progress = {
            "start": "Connecting the VPN and checking its status…",
            "stop": "Disconnecting the VPN and checking its status…",
            "restart": "Restarting the VPN and checking its status…",
        }[action]
        self.start_task(
            partial(operate_vpn, action, **self.connection_options()), self.service_status,
            progress,
            partial(self.operation_finished, self.service_status),
        )

    def connection_options(self):
        if self.settings.uses_system_target and self.settings.timeout == AppSettings().timeout:
            return {}
        return {"settings": self.settings}

    def periodic_refresh(self):
        if QApplication.activeModalWidget() is None:
            self.check_status()

    def check_status(self, include_internet=False):
        self.start_task(
            partial(check_connection, include_internet, **self.connection_options()), self.service_status,
            "Checking the connection…" if include_internet else "Checking VPN service…",
            self.connection_checked,
        )

    def operation_finished(self, target, result, *, action=None):
        if result.success and action == "apply":
            self.record_applied_profile(redact_text(self.profile["name"]))
        if action == "restore" and result.success:
            self.record_applied_profile("")
            self.backup_list.clear()
        if result.success and action in {"apply", "restore"}:
            self.validated_config = None
        self.display_connection(result.connection, reset_internet=not result.success)
        self.report(target, result.message, "success" if result.success else "error")
        self.log_connection(result.connection)

    def connection_checked(self, connection):
        self.display_connection(connection)
        self.service_status.clear()
        self.log_connection(connection)

    def display_connection(self, connection, reset_internet=False):
        self.service_badge.setText(connection.service.capitalize())
        tone = {
            "active": "success", "inactive": "error", "failed": "error", "unavailable": "neutral",
        }.get(connection.service, "warning")
        set_tone(self.service_badge, tone)
        detail = connection.service_error
        service = self.settings.service
        if not detail:
            detail = service
        elif service not in detail:
            detail = f"{service} · {detail}"
        self.service_detail.setText(detail)
        self.tun_value.setText(connection.interface)
        set_tone(self.tun_value, {
            "Up": "success", "Down": "error", "Absent": "warning",
        }.get(connection.interface, "neutral"))
        identity = (connection.service, connection.interface, connection.service_pid)
        if reset_internet or identity != self.last_connection:
            self.network_checked_at = None
            self.ip_value.setText("Not checked")
            self.internet_value.setText("Not checked")
            self.network_detail.clear()
            set_tone(self.ip_value, "neutral")
            set_tone(self.internet_value, "neutral")
        self.last_connection = identity
        if connection.internet is not None:
            self.network_checked_at = connection.checked_at
            self.ip_value.setText(connection.public_ip or "Unavailable")
            self.internet_value.setText(connection.internet)
            self.network_detail.setText(connection.detail)
            set_tone(self.ip_value, "warning" if connection.public_ip == "Unavailable" else "success")
            set_tone(self.internet_value, "success" if connection.internet == "Reachable" else "error")
        timestamp = (self.network_checked_at or connection.checked_at).astimezone()
        self.checked_value.setText(timestamp.strftime("%d %b %Y, %H:%M:%S"))
        self.checked_value.setToolTip("Latest HTTPS check" if self.network_checked_at else "Latest local status check")
        self.refresh_profile_label()

    def refresh_profile_label(self):
        name = self.settings.last_applied
        if not self.settings.uses_system_target:
            name = ""
        self.active_profile.setText(
            f"Last applied profile · {redact_text(name)}" if name else "Active profile · Unknown to this app"
        )

    def record_applied_profile(self, name):
        self.settings = replace(self.settings, last_applied=name)
        try:
            self.settings_store.save(self.settings)
        except ProfileError as error:
            self.report(self.preferences.status, str(error), "error")
        self.refresh_profile_label()

    def configure_settings(self):
        self.refresh_timer.stop()
        if self.settings.refresh_seconds:
            self.refresh_timer.start(self.settings.refresh_seconds * 1000)
        self.setStyleSheet(STYLE if self.settings.theme == "dark" else "")
        self.interface_title.setText(f"TUN interface · {self.settings.interface}")
        role = "Active configuration" if self.settings.uses_system_target else "Diagnostic configuration"
        self.config_location.setText(f"{role} · {self.settings.config_path}")
        xray = Path(self.settings.xray_binary)
        source = BASE_CONFIG if self.settings.config_path == str(ACTIVE_CONFIG) else Path(self.settings.config_path)
        binary_status = "Xray executable found" if xray.is_file() and os.access(xray, os.X_OK) else "Xray executable unavailable"
        template_status = "draft template readable" if source.is_file() and os.access(source, os.R_OK) else "draft template unavailable"
        helper_status = "privileged helper found" if HELPER.is_file() else "privileged helper unavailable"
        self.preferences.detected.setText(f"{binary_status} · {template_status} · {helper_status}")
        self.refresh_profile_label()

    def save_settings(self, values):
        if self.worker is not None:
            return
        try:
            settings = checked_settings({**values, "last_applied": self.settings.last_applied})
            self.settings_store.save(settings)
        except ProfileError as error:
            self.report(self.preferences.status, str(error), "error")
            return
        previous = self.settings
        self.settings = settings
        if (settings.config_path, settings.xray_binary) != (previous.config_path, previous.xray_binary):
            self.select_profile(self.profile, self.profile_key)
        self.configure_settings()
        self.update_controls()
        self.report(self.preferences.status, "Settings saved.", "success")
        if (settings.service, settings.interface) != (previous.service, previous.interface):
            self.last_connection = None
            self.check_status()

    def clear_activity(self):
        if not self.confirm("Clear application activity?", "Clear this app's activity history?"):
            return
        try:
            self.history.clear()
        except ProfileError as error:
            self.activity_warning.setText(str(error))
            return
        self.activity.clear()
        self.activity_warning.setText("Application activity cleared.")

    def log_connection(self, connection):
        text = f"Service {connection.service} · TUN {connection.interface.lower()}"
        if connection.internet is not None:
            text += f" · Internet {connection.internet.lower()}"
            text += " · Public IP " + ("unavailable" if connection.public_ip in (None, "Unavailable") else "retrieved")
        self.log(text)
        if connection.service_error:
            self.log(connection.service_error)
        if connection.detail:
            self.log(connection.detail)

    def log(self, text):
        self.activity.appendPlainText(self.history.record(text))
        self.activity_warning.setText(self.history.error)

    def report(self, widget, message, tone="neutral"):
        widget.setText(redact_text(message))
        set_tone(widget, tone)
        self.log(message)

    def start_task(self, task, target, progress, on_success):
        """Register one worker and leave the event loop available until it finishes."""
        if self.worker is not None:
            return
        target.setText(progress)
        set_tone(target, "warning")
        self.log(progress)
        self.worker = TaskThread(task, self)
        self.worker_label = target
        self.worker_callback = on_success
        self.update_controls()
        self.worker.finished.connect(self.task_finished)
        self.worker.start()

    def task_finished(self):
        worker = self.worker
        if worker.error:
            self.report(self.worker_label, worker.error, "error")
        elif worker.result is None:
            self.report(self.worker_label, "The operation did not report a result.", "error")
        else:
            self.worker_callback(worker.result)
        self.worker = None
        worker.deleteLater()
        self.update_controls()
        if self.close_after_task:
            self.close()

    def update_controls(self):
        ready = self.worker is None
        system_ready = ready and self.settings.uses_system_target
        self.dashboard_progress.setVisible(not ready and self.worker_label is self.service_status)
        has_profile = ready and self.profile is not None
        for widget in (*self.service_buttons, self.ip_button, self.link_input, self.import_button, self.profile_list):
            widget.setEnabled(ready)
        for widget in (*self.service_buttons[:3], self.backup_history_button):
            widget.setEnabled(system_ready)
        self.restore_button.setEnabled(system_ready and bool(self.backup_list.currentText()))
        self.backup_list.setEnabled(system_ready)
        self.import_file_button.setEnabled(ready)
        self.clear_activity_button.setEnabled(ready)
        self.preferences.save_button.setEnabled(ready)
        for widget in (self.generate_button, self.validate_button):
            widget.setEnabled(has_profile)
        self.save_profile_button.setEnabled(has_profile and self.profile_key is None)
        self.rename_button.setEnabled(has_profile and self.profile_key is not None)
        self.delete_button.setEnabled(has_profile and self.profile_key is not None)
        self.duplicate_button.setEnabled(has_profile and self.profile_key is not None)
        self.edit_profile_button.setEnabled(has_profile)
        self.export_profile_button.setEnabled(has_profile)
        self.save_config_button.setEnabled(ready and self.generated_config is not None)
        self.apply_button.setEnabled(system_ready and has_profile and self.validated_config is not None)

    def closeEvent(self, event):
        if self.worker is not None:
            self.close_after_task = True
            self.worker_label.setText("Waiting for the current operation to finish…")
            event.ignore()
            return
        super().closeEvent(event)


if __name__ == "__main__":
    if os.geteuid() == 0:
        sys.exit("Run VLESS VPN Manager as your regular Ubuntu user.")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("vless-manager")
    app.setApplicationDisplayName("VLESS VPN Manager")
    app.setDesktopFileName("vless-manager")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("vless-manager.png"))))
    window = VlessManager()
    window.show()
    sys.exit(app.exec())

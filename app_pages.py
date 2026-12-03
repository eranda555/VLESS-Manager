"""Qt forms for profile editing and application preferences."""

from dataclasses import asdict

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from settings import AppSettings


class ProfileEditor(QDialog):
    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit profile")
        self.setMinimumWidth(420)
        self.profile = profile
        layout = QFormLayout(self)
        self.fields = {}
        for key, label in (
            ("name", "Profile name"), ("server", "Server address"), ("sni", "TLS SNI"),
            ("fingerprint", "TLS fingerprint"), ("alpn", "ALPN"), ("flow", "VLESS flow"),
        ):
            field = QLineEdit(profile[key])
            self.fields[key] = field
            layout.addRow(label, field)
        self.fields["name"].setMaxLength(120)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(profile["port"])
        layout.addRow("Port", self.port)
        self.uuid = QLineEdit()
        self.uuid.setEchoMode(QLineEdit.EchoMode.Password)
        self.uuid.setPlaceholderText("Leave blank to keep the saved credential")
        layout.addRow("New UUID", self.uuid)
        layout.addRow("Transport and security", QLabel("TCP · TLS · encryption=none"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def values(self):
        return {
            **self.profile, **{key: field.text().strip() for key, field in self.fields.items()},
            "port": self.port.value(), "uuid": self.uuid.text().strip() or self.profile["uuid"],
        }


class SettingsPage(QScrollArea):
    submitted = Signal(dict)

    def __init__(self, settings):
        super().__init__()
        self.setWidgetResizable(True)
        content = QWidget()
        self.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 18, 16, 18)
        heading = QLabel("Application settings")
        heading.setProperty("kind", "heading")
        layout.addWidget(heading)
        hint = QLabel(
            "Custom paths, service names, and interfaces are used for diagnostics and drafts. "
            "Apply, restore and VPN controls use the trusted system target."
        )
        hint.setWordWrap(True)
        hint.setProperty("kind", "muted")
        layout.addWidget(hint)
        form = QFormLayout()
        self.fields = {}
        for key, label in (
            ("xray_binary", "Xray binary"), ("config_path", "Xray configuration"),
            ("service", "Systemd service"), ("interface", "VPN interface"),
        ):
            self.fields[key] = QLineEdit()
            form.addRow(label, self.fields[key])
        self.timeout = QSpinBox()
        self.timeout.setRange(1, 30)
        self.timeout.setSuffix(" s")
        form.addRow("HTTPS timeout per request", self.timeout)
        self.refresh = QSpinBox()
        self.refresh.setRange(0, 3600)
        self.refresh.setSpecialValueText("Off")
        self.refresh.setSuffix(" s")
        form.addRow("Local status refresh", self.refresh)
        self.theme = QComboBox()
        self.theme.addItem("Dark", "dark")
        self.theme.addItem("System", "system")
        form.addRow("Theme", self.theme)
        self.startup = QCheckBox("Check systemd and the interface at launch")
        form.addRow("Startup", self.startup)
        layout.addLayout(form)
        actions = QHBoxLayout()
        self.save_button = QPushButton("Save Settings")
        self.save_button.clicked.connect(lambda checked=False: self.submitted.emit(self.values()))
        reset = QPushButton("Use Defaults")
        reset.clicked.connect(lambda checked=False: self.fill(AppSettings()))
        actions.addWidget(self.save_button)
        actions.addWidget(reset)
        actions.addStretch()
        layout.addLayout(actions)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.detected = QLabel()
        self.detected.setWordWrap(True)
        self.detected.setProperty("kind", "muted")
        layout.addWidget(self.status)
        layout.addWidget(self.detected)
        layout.addStretch()
        self.fill(settings)

    def fill(self, settings):
        values = asdict(settings)
        for key, field in self.fields.items():
            field.setText(values[key])
        self.timeout.setValue(settings.timeout)
        self.refresh.setValue(settings.refresh_seconds)
        self.theme.setCurrentIndex(self.theme.findData(settings.theme))
        self.startup.setChecked(settings.check_on_start)

    def values(self):
        return {
            **{key: field.text().strip() for key, field in self.fields.items()},
            "timeout": self.timeout.value(), "refresh_seconds": self.refresh.value(),
            "theme": self.theme.currentData(), "check_on_start": self.startup.isChecked(),
        }

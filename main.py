import sys
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QLabel,
    QTextEdit,
    QPushButton,
)

class VlessManager(QMainWindow):
    def _init_(self):
        super()._init_()

        self.setWindowTitle("VLESS VPN Manager")
        self.setMinimumSize(650, 4550)

        #main widndow
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout(central_widget)

        #heading
        title = QLabel("VLESS VPN Manager")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")

        # VLESS link input
        link_label = QLabel("Enter your VLESS link:")

        self.link_input = QTextEdit()
        self.link_input.setPlaceholderText("Paste your vless:// link here...")
        self.link_input.setMaximumHeight(100)

        # Import button
        import_button = QPushButton("Import VLESS Link")
        import_button.clicked.connect(self.import_link)

        # Server information
        self.result_label = QLabel("Server information will appear here.")

        # Add widgets
        layout.addWidget(title)
        layout.addWidget(link_label)
        layout.addWidget(self.link_input)
        layout.addWidget(import_button)
        layout.addWidget(self.result_label)

    def import_link(self):
        link = self.link_input.toPlainText().strip()

        if not link.startswith("vless://"):
            self.result_label.setText("Invalid link. Please enter a VLESS link.")
            return

        self.result_label.setText(
            "VLESS link received successfully!\n"
            "Next, we will extract the server configuration."
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)

    window = VlessManager()
    window.show()

    sys.exit(app.exec())
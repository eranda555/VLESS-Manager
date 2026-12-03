STYLE = """
QWidget {
    background: #141923;
    color: #e7ebf2;
    font-size: 14px;
}
QLabel { background: transparent; }
QLabel[kind="title"] { font-size: 26px; font-weight: 700; }
QLabel[kind="heading"] { font-size: 16px; font-weight: 700; }
QLabel[kind="value"] { font-size: 16px; font-weight: 600; }
QLabel[kind="muted"] { color: #a5afc1; }
QLabel[tone="success"] { color: #83e6c4; }
QLabel[tone="warning"] { color: #f6cb81; }
QLabel[tone="error"] { color: #ffaaa8; }
QFrame[kind="card"] {
    background: #1b2230;
    border: 1px solid #343e51;
    border-radius: 12px;
}
QLabel#serviceBadge {
    background: #2c3647;
    border-radius: 10px;
    padding: 6px 10px;
    font-weight: 700;
}
QLabel#serviceBadge[tone="success"] { background: #173e37; }
QLabel#serviceBadge[tone="error"] { background: #412c37; }
QLabel#serviceBadge[tone="warning"] { background: #4a3924; }
QTabWidget::pane { border: 0; }
QTabBar::tab {
    color: #a5afc1;
    border-bottom: 2px solid transparent;
    min-height: 34px;
    padding: 2px 17px 6px;
}
QTabBar::tab:selected { color: #e7ebf2; border-bottom-color: #76d9b8; }
QTabBar::tab:hover { color: #e7ebf2; }
QPushButton {
    background: #252e3e;
    border: 1px solid #46536a;
    border-radius: 7px;
    padding: 8px 12px;
}
QPushButton:hover { background: #303c50; }
QPushButton:pressed { background: #202838; }
QPushButton:focus, QLineEdit:focus, QListWidget:focus, QPlainTextEdit:focus {
    border: 1px solid #76d9b8;
}
QPushButton[kind="primary"] {
    background: #9be9cf;
    border-color: #9be9cf;
    color: #142c26;
    font-weight: 700;
}
QPushButton[kind="primary"]:hover { background: #b6f7e2; }
QPushButton:disabled, QPushButton[kind="primary"]:disabled {
    background: #1b2230;
    border-color: #343e51;
    color: #8591a7;
}
QLineEdit, QListWidget, QPlainTextEdit {
    background: #111620;
    border: 1px solid #3b465a;
    border-radius: 8px;
    padding: 8px;
    selection-background-color: #32584f;
    selection-color: #eefbf6;
}
QListWidget::item { padding: 6px; }
QScrollArea { border: 0; }
QPlainTextEdit#jsonPreview { font-family: monospace; font-size: 13px; }
QScrollBar:vertical, QScrollBar:horizontal {
    background: #141923;
    border: 0;
    margin: 2px;
}
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle { background: #46536a; border-radius: 4px; }
QScrollBar::handle:hover { background: #687790; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QProgressBar { background: #263347; border: 0; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background: #f6cb81; border-radius: 2px; }
"""

# -*- coding: utf-8 -*-
"""应用界面样式（浅色工程风，蓝色强调色）。"""

QSS = r"""
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "SimSun";
    font-size: 9pt;
    color: #1f2937;
}
QMainWindow, QDialog {
    background: #f2f5f9;
}
QWidget#pageRoot {
    background: #f2f5f9;
}
QFrame#headerBar {
    background: #ffffff;
    border-bottom: 1px solid #dde3ea;
}
QLabel#appTitle {
    font-size: 13pt;
    font-weight: 700;
    color: #12325c;
}
QLabel#projectName {
    font-size: 11pt;
    font-weight: 700;
    color: #1e3a5f;
}
QLabel#muted {
    color: #6b7280;
}
QLabel#sectionTitle {
    font-size: 11pt;
    font-weight: 700;
    color: #17365d;
}
QLabel#cardTitle {
    color: #6b7280;
    font-size: 9pt;
}
QLabel#cardValue {
    font-size: 13pt;
    font-weight: 700;
    color: #12325c;
}
QFrame#card {
    background: #ffffff;
    border: 1px solid #e1e7ee;
    border-radius: 8px;
}
QFrame#tipBox {
    background: #f6f9ff;
    border: 1px solid #d6e4ff;
    border-radius: 6px;
}
QToolButton#dataInputBtn {
    background: #1769e0;
    color: #ffffff;
    border: none;
    border-radius: 6px;
    padding: 9px 20px;
    font-size: 10.5pt;
    font-weight: 700;
}
QToolButton#dataInputBtn:hover {
    background: #0f57c4;
}
QToolButton#dataInputBtn:pressed {
    background: #0c49a6;
}
QToolButton#dataInputBtn::menu-indicator {
    image: none;
    width: 0px;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    border-radius: 5px;
    padding: 6px 14px;
    color: #1f2937;
}
QPushButton:hover {
    background: #f5f9ff;
    border-color: #7aa7e8;
}
QPushButton:pressed {
    background: #e8f1ff;
}
QPushButton:disabled {
    color: #9ca3af;
    background: #f3f4f6;
    border-color: #e5e7eb;
}
QPushButton#primaryBtn {
    background: #1769e0;
    color: #ffffff;
    border: 1px solid #1769e0;
    font-weight: 700;
    padding: 7px 18px;
}
QPushButton#primaryBtn:hover {
    background: #0f57c4;
    border-color: #0f57c4;
}
QPushButton#primaryBtn:disabled {
    background: #9db7dd;
    border-color: #9db7dd;
    color: #ffffff;
}
QPushButton#dangerBtn {
    color: #b42318;
    border-color: #f1b5ae;
    background: #fff7f6;
}
QPushButton#dangerBtn:hover {
    background: #fdecea;
}
QPushButton#linkBtn {
    border: none;
    background: transparent;
    color: #1769e0;
    padding: 4px 6px;
}
QPushButton#linkBtn:hover {
    text-decoration: underline;
    background: transparent;
}
QLineEdit, QComboBox, QSpinBox, QDateEdit, QTextEdit, QPlainTextEdit {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    border-radius: 4px;
    padding: 5px 7px;
    selection-background-color: #cfe0ff;
    selection-color: #0b2545;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {
    border: 1px solid #1769e0;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDateEdit:disabled {
    background: #f3f4f6;
    color: #9ca3af;
}
QComboBox::drop-down, QDateEdit::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    selection-background-color: #dbe8ff;
    selection-color: #0b2545;
    outline: none;
}
QTabWidget::pane {
    border: none;
    background: transparent;
    top: 0px;
}
QTabBar::tab {
    background: transparent;
    padding: 8px 0px;
    margin-right: 4px;
    color: #4b5563;
    border-bottom: 2px solid transparent;
    font-size: 9.5pt;
}
QTabBar::tab:hover {
    color: #1769e0;
}
QTabBar::tab:selected {
    color: #1769e0;
    font-weight: 700;
    border-bottom: 2px solid #1769e0;
}
QTableWidget, QTableView {
    background: #ffffff;
    alternate-background-color: #fafbfd;
    border: 1px solid #dde3ea;
    border-radius: 4px;
    gridline-color: #e5e9f0;
    selection-background-color: #dbe8ff;
    selection-color: #0b2545;
    outline: none;
}
QHeaderView::section {
    background: #eef2f7;
    color: #1f3b5e;
    border: none;
    border-right: 1px solid #dde3ea;
    border-bottom: 1px solid #d3dbe5;
    padding: 5px 6px;
    font-weight: 700;
}
QTableCornerButton::section {
    background: #eef2f7;
    border: none;
    border-right: 1px solid #dde3ea;
    border-bottom: 1px solid #d3dbe5;
}
QGroupBox {
    background: #ffffff;
    border: 1px solid #e1e7ee;
    border-radius: 7px;
    margin-top: 12px;
    padding: 10px 12px 10px 12px;
    font-weight: 700;
    color: #17365d;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 5px;
}
QRadioButton, QCheckBox {
    spacing: 6px;
}
QListWidget {
    background: #ffffff;
    border: 1px solid #dde3ea;
    border-radius: 6px;
    outline: none;
    padding: 4px;
}
QListWidget::item {
    padding: 9px 10px;
    border-radius: 4px;
    margin: 2px 2px;
}
QListWidget::item:selected {
    background: #dbe8ff;
    color: #0b2545;
}
QListWidget::item:hover {
    background: #eef5ff;
}
QStatusBar {
    background: #ffffff;
    border-top: 1px solid #dde3ea;
    color: #4b5563;
}
QMenu {
    background: #ffffff;
    border: 1px solid #cfd8e3;
    padding: 5px;
    border-radius: 6px;
}
QMenu::item {
    padding: 8px 24px 8px 12px;
    border-radius: 4px;
}
QMenu::item:selected {
    background: #eaf2ff;
    color: #0b2545;
}
QProgressDialog {
    background: #ffffff;
}
QScrollBar:vertical {
    background: #f3f5f8;
    width: 12px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: #c3ccd8;
    border-radius: 5px;
    min-height: 28px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background: #9aa9bb;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: #f3f5f8;
    height: 12px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background: #c3ccd8;
    border-radius: 5px;
    min-width: 28px;
    margin: 2px;
}
QScrollBar::handle:horizontal:hover {
    background: #9aa9bb;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
"""

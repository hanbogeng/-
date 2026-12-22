# -*- coding: utf-8 -*-
"""检测报表生成 — 程序入口。"""
from __future__ import annotations

import sys


def _make_icon():
    from PyQt5.QtCore import Qt, QRectF
    from PyQt5.QtGui import QIcon, QPainter, QPixmap, QColor, QBrush, QPen, QFont

    size = 256
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setBrush(QBrush(QColor("#1769e0")))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(QRectF(10, 10, 236, 236), 46, 46)
    # 报表线条
    pen = QPen(QColor("#ffffff"))
    pen.setWidth(14)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(62, 78, 194, 78)
    p.drawLine(62, 122, 194, 122)
    p.drawLine(62, 166, 150, 166)
    # 位移折线（强调色）
    pen2 = QPen(QColor("#9fe0ff"))
    pen2.setWidth(13)
    pen2.setCapStyle(Qt.RoundCap)
    pen2.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen2)
    p.drawLine(62, 208, 112, 196)
    p.drawLine(112, 196, 150, 208)
    p.drawLine(150, 208, 194, 176)
    p.end()
    return QIcon(pix)


def _install_excepthook():
    """捕获界面回调中的未处理异常：记录日志并提示，而不是让进程直接退出。"""
    import datetime
    import os
    import tempfile
    import traceback

    log_path = os.path.join(tempfile.gettempdir(), "检测报表生成_错误日志.txt")

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}]\n{text}\n")
        except Exception:
            pass
        try:
            from PyQt5.QtWidgets import QApplication, QMessageBox
            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None, "程序出现异常",
                    "操作过程中出现未预期的错误，本次操作已中止，工程数据不受影响。\n\n"
                    f"{exc_type.__name__}: {exc}\n\n详细信息已记录到：\n{log_path}")
        except Exception:
            pass
        try:
            sys.__stderr__.write(text)
        except Exception:
            pass

    sys.excepthook = hook


def main() -> int:
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("检测报表生成")
    app.setOrganizationName("JCReportTool")
    app.setStyle("Fusion")
    font = QFont("Microsoft YaHei UI", 9)
    app.setFont(font)
    try:
        app.setWindowIcon(_make_icon())
    except Exception:
        pass

    from ui.styles import QSS
    from ui.main_window import AppController

    app.setStyleSheet(QSS)
    _install_excepthook()
    controller = AppController()
    controller.start()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())

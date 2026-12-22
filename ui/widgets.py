# -*- coding: utf-8 -*-
"""通用界面控件。"""
from __future__ import annotations

from PyQt5.QtCore import QSize
from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtWidgets import QTabBar


class AppTabBar(QTabBar):
    """按文字实际宽度计算标签尺寸，避免高 DPI 缩放或样式表下文字左右被裁切。"""

    def __init__(self, parent=None, pad_h: int = 28, min_w: int = 108, min_h: int = 44):
        super().__init__(parent)
        self._pad_h = pad_h
        self._min_w = min_w
        self._min_h = min_h

    def _metrics(self) -> QFontMetrics:
        f = QFont(self.font())
        f.setBold(True)  # 选中标签为粗体，按较宽的粗体计算
        return QFontMetrics(f)

    def tabSizeHint(self, index: int) -> QSize:
        text = self.tabText(index)
        fm = self._metrics()
        w = max(self._min_w, fm.horizontalAdvance(text) + 2 * self._pad_h)
        h = max(self._min_h, fm.height() + 20)
        return QSize(w, h)

    def minimumTabSizeHint(self, index: int) -> QSize:
        return self.tabSizeHint(index)

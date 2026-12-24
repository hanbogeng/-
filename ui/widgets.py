# -*- coding: utf-8 -*-
"""通用界面控件。"""
from __future__ import annotations

from PyQt5.QtCore import QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QSizePolicy,
    QTabBar,
    QWidget,
)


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


class MarqueeLabel(QWidget):
    """单行文本标签：文字超出显示区时从右向左循环滚动播放。"""

    def __init__(self, text: str = "", parent=None, interval: int = 40,
                 step: float = 1.0, gap: float = 36.0):
        super().__init__(parent)
        self._text = str(text or "")
        self._offset = 0.0
        self._step = float(step)
        self._gap = float(gap)
        self._text_color = QColor("#1f2937")
        self._timer = QTimer(self)
        self._timer.setInterval(int(interval))
        self._timer.timeout.connect(self._on_timeout)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setToolTip("")

    def text(self) -> str:
        return self._text

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        w = min(2000, max(10, int(self._text_width())))
        return QSize(w, fm.height() + 8)

    def minimumSizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(10, fm.height() + 6)

    def setText(self, text: str):
        self._text = str(text or "")
        self._offset = 0.0
        self._sync_scroll()
        self.update()

    def setTextColor(self, color):
        self._text_color = QColor(color)
        self.update()

    def _text_width(self) -> float:
        fm = QFontMetrics(self.font())
        return float(fm.horizontalAdvance(self._text))

    @property
    def should_scroll(self) -> bool:
        return self.width() > 0 and self._text_width() > float(self.width()) + 0.5

    def is_scrolling(self) -> bool:
        return self._timer.isActive()

    @property
    def scroll_offset(self) -> float:
        return self._offset

    def _sync_scroll(self):
        if self.should_scroll:
            if self.isVisible() and not self._timer.isActive():
                self._timer.start()
        else:
            if self._timer.isActive():
                self._timer.stop()
            self._offset = 0.0

    def start_scroll(self):
        """立即进入滚动状态（菜单项显示时调用；也便于测试）。"""
        if self.should_scroll and not self._timer.isActive():
            self._timer.start()
        elif not self.should_scroll:
            self._offset = 0.0
        self.update()

    def _on_timeout(self):
        self.advance(self._step)

    def advance(self, delta: float = 1.0):
        if not self.should_scroll:
            self._offset = 0.0
            return
        total = self._text_width() + self._gap
        if total <= 0:
            return
        self._offset = (self._offset + float(delta)) % total
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_scroll()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        self._offset = 0.0

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_scroll()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.TextAntialiasing, True)
            p.setPen(self._text_color)
            fm = QFontMetrics(self.font())
            y = (self.height() + fm.ascent() - fm.descent()) / 2.0
            text_w = self._text_width()
            if self._timer.isActive() and self.should_scroll:
                x = -self._offset
                p.drawText(int(round(x)), int(round(y)), self._text)
                if x + text_w < self.width():
                    p.drawText(int(round(x + text_w + self._gap)), int(round(y)), self._text)
            else:
                p.drawText(0, int(round(y)), self._text)
        finally:
            p.end()


class ComboMenuItem(QWidget):
    """下拉菜单中的组合项：支持选中标记、悬停提示与超长名称跑马灯。"""

    clicked = pyqtSignal()

    def __init__(self, text: str, tooltip: str = "", checked: bool = False,
                 parent=None, width: int = 248, height: int = 30):
        super().__init__(parent)
        self._hover = False
        self._checked = bool(checked)
        self._tooltip = str(tooltip or "")
        self.setAttribute(Qt.WA_Hover, True)
        self.setMouseTracking(True)
        self.setFixedSize(int(width), int(height))
        self.setCursor(Qt.PointingHandCursor)
        if self._tooltip:
            self.setToolTip(self._tooltip)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 26, 0)
        layout.setSpacing(0)
        self.label = MarqueeLabel(text, self)
        self.label.setToolTip(self._tooltip)
        layout.addWidget(self.label)
        self.setChecked(self._checked)

    def text(self) -> str:
        return self.label.text()

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, checked: bool):
        self._checked = bool(checked)
        font = QFont(self.font())
        font.setBold(self._checked)
        self.label.setFont(font)
        self.label.setTextColor("#0b4ea2" if self._checked else "#1f2937")
        self.update()

    def setToolTipText(self, tooltip: str):
        self._tooltip = str(tooltip or "")
        self.setToolTip(self._tooltip)
        self.label.setToolTip(self._tooltip)

    def enterEvent(self, event):
        self._hover = True
        self.label.start_scroll()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        # 菜单弹出后若名称超出显示区则开始滚动
        self.label.start_scroll()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing, True)
            rect = self.rect().adjusted(1, 1, -1, -1)
            if self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#eaf2ff"))
                p.drawRoundedRect(rect, 4, 4)
            elif self._checked:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#f3f8ff"))
                p.drawRoundedRect(rect, 4, 4)
            if self._checked:
                pen = QPen(QColor("#1769e0"))
                pen.setWidthF(1.9)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                cy = self.height() / 2.0
                rx = self.width() - 18.0
                p.drawLine(int(rx), int(cy), int(rx + 4), int(cy + 4))
                p.drawLine(int(rx + 4), int(cy + 4), int(rx + 10), int(cy - 4))
        finally:
            p.end()

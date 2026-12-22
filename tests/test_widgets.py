# -*- coding: utf-8 -*-
"""页签栏尺寸回归：按文字实际宽度计算标签宽度，避免高 DPI/样式表下首末文字被裁切。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtWidgets import QApplication, QTabWidget, QWidget

from ui.styles import QSS
from ui.widgets import AppTabBar


class AppTabBarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)

    def test_tab_width_fits_text(self):
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.setTabBar(AppTabBar(tabs, pad_h=22, min_w=96, min_h=40))
        tabs.addTab(QWidget(), "水平位移监测数据（X / Y）")
        tabs.addTab(QWidget(), "竖向位移监测数据（H）")
        bar = tabs.tabBar()
        f = QFont(bar.font())
        f.setBold(True)
        fm = QFontMetrics(f)
        for i in range(tabs.count()):
            hint = bar.tabSizeHint(i)
            text = tabs.tabText(i)
            self.assertGreaterEqual(hint.width(), fm.horizontalAdvance(text) + 2 * 22)
            self.assertGreaterEqual(hint.width(), 96)
            self.assertGreaterEqual(hint.height(), 40)
            self.assertGreaterEqual(bar.minimumTabSizeHint(i).width(),
                                   fm.horizontalAdvance(text) + 2 * 22)

    def test_calc_result_tab_width_fits_text(self):
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.setTabBar(AppTabBar(tabs, pad_h=28, min_w=140, min_h=40))
        for t in ("水平位移计算结果", "竖向位移计算结果"):
            tabs.addTab(QWidget(), t)
        bar = tabs.tabBar()
        f = QFont(bar.font())
        f.setBold(True)
        fm = QFontMetrics(f)
        for i in range(tabs.count()):
            hint = bar.tabSizeHint(i)
            self.assertGreaterEqual(hint.width(),
                                    fm.horizontalAdvance(tabs.tabText(i)) + 2 * 28)
            self.assertGreaterEqual(hint.width(), 140)
            self.assertGreaterEqual(hint.height(), 40)

    def test_main_tab_width_fits_text(self):
        tabs = QTabWidget()
        tabs.setTabBar(AppTabBar(tabs))
        for t in ("工程概述", "数据汇总", "计算核对", "报表输出"):
            tabs.addTab(QWidget(), t)
        bar = tabs.tabBar()
        for i in range(tabs.count()):
            self.assertGreaterEqual(bar.tabSizeHint(i).width(),
                                    QFontMetrics(self.app.font()).horizontalAdvance(tabs.tabText(i)) + 2 * 28)
            self.assertGreaterEqual(bar.tabSizeHint(i).height(), 44)


if __name__ == "__main__":
    unittest.main()

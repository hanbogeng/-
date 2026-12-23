# -*- coding: utf-8 -*-
"""页签栏尺寸回归：按文字实际宽度计算标签宽度，避免高 DPI/样式表下首末文字被裁切。"""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QTabWidget, QWidget

from ui.dialogs import RoundConflictDialog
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


class RoundConflictDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)

    def _conflicts(self):
        return [
            {"round": 2, "diffs": [
                {"round": 2, "kind": "h", "point": "JC1", "field": "X",
                 "old": 100.002, "new": 100.502},
                {"round": 2, "kind": "v", "point": "JC2", "field": "H",
                 "old": 39.988, "new": None},
            ]},
            {"round": 4, "diffs": [
                {"round": 4, "kind": "date", "point": "", "field": "观测日期",
                 "old": "2025-03-04", "new": "2025-03-05"},
            ]},
        ]

    def test_shows_rounds_and_field_diffs_and_choices(self):
        dlg = RoundConflictDialog(None, self._conflicts(), new_round_count=3, identical_count=1)
        self.assertEqual(dlg.conflict_rounds, [2, 4])
        self.assertIsNone(dlg.choice)
        self.assertEqual(dlg.detail_rows, [
            ("第2次", "水平位移 X", "JC1", "100.002", "100.502"),
            ("第2次", "竖向位移 H", "JC2", "39.988", "（无值）"),
            ("第4次", "观测日期", "—", "2025-03-04", "2025-03-05"),
        ])
        texts = [lab.text() for lab in dlg.findChildren(QLabel)]
        joined = "\n".join(texts)
        self.assertIn("第2次、第4次", joined)
        self.assertIn("3 期新增观测", joined)
        self.assertIn("不会重复累加", joined)
        self.assertIn("作出选择前", joined)
        buttons = {b.text(): b for b in dlg.findChildren(QPushButton)}
        self.assertIn("保留原本数据", buttons)
        self.assertIn("将最新数据写入覆盖原本数据", buttons)
        self.assertIn("取消导入", buttons)

    def test_choice_buttons_set_choice(self):
        dlg = RoundConflictDialog(None, self._conflicts())
        dlg._choose_keep()
        self.assertEqual((dlg.choice, dlg.result()), ("keep", QDialog.Accepted))
        dlg2 = RoundConflictDialog(None, self._conflicts())
        dlg2._choose_overwrite()
        self.assertEqual((dlg2.choice, dlg2.result()), ("overwrite", QDialog.Accepted))


if __name__ == "__main__":
    unittest.main()

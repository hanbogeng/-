# -*- coding: utf-8 -*-
"""页签栏尺寸回归：按文字实际宽度计算标签宽度，避免高 DPI/样式表下首末文字被裁切。"""
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtGui import QFont, QFontMetrics
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QTabWidget, QWidget

from ui.dialogs import ChartExportDialog, PointComboDialog, RoundConflictDialog, SettingsDialog
from ui.styles import QSS
from ui.widgets import AppTabBar, ComboMenuItem, MarqueeLabel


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
        for t in ("工程概览", "数据汇总", "计算核对", "变化曲线图", "报表输出"):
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


class ChartExportDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jcchartdlg_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_title_sync_default_path_and_accept(self):
        dlg = ChartExportDialog(None, "水平位移变化曲线图", self.tmp, "测试工程", "H")
        self.assertEqual(dlg.title_edit.text(), "水平位移变化曲线图")
        self.assertTrue(dlg.path_edit.text().endswith("测试工程_水平位移变化曲线图.png"))
        self.assertTrue(dlg.path_edit.text().startswith(os.path.abspath(self.tmp)))
        # 修改图名时默认路径自动同步
        dlg.title_edit.setText("自定义图名")
        dlg._on_title_edited("自定义图名")
        self.assertTrue(dlg.path_edit.text().endswith("测试工程_自定义图名.png"))
        dlg._accept()
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.assertEqual(dlg.result_title, "自定义图名")
        self.assertTrue(dlg.result_path.endswith("测试工程_自定义图名.png"))
        self.assertTrue(os.path.isabs(dlg.result_path))

    def test_manual_path_not_overwritten_by_title_and_ext_added(self):
        dlg = ChartExportDialog(None, "图", self.tmp, "工程", "V")
        custom = os.path.join(self.tmp, "手动文件")
        dlg.path_edit.setText(custom)
        dlg._on_path_edited(custom)
        dlg.title_edit.setText("新图名")
        dlg._on_title_edited("新图名")
        self.assertEqual(dlg.path_edit.text(), custom)
        dlg._accept()
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.assertEqual(dlg.result_path, os.path.abspath(custom) + ".png")

    def test_empty_title_rejected(self):
        dlg = ChartExportDialog(None, "图", self.tmp, "工程", "H")
        dlg.title_edit.setText("   ")
        calls = []
        with patch("ui.dialogs.QMessageBox.warning",
                   side_effect=lambda parent, title, text: calls.append((title, text))):
            dlg._accept()
        self.assertTrue(calls)
        self.assertNotEqual(dlg.result(), QDialog.Accepted)
        self.assertEqual(dlg.result_title, "")


class SettingsAngleDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)

    def _dlg(self):
        return SettingsDialog(None, {"name": "测试工程", "main_slide_angle": ""})

    def test_angle_empty_or_valid_saved(self):
        dlg = self._dlg()
        self.assertIn("main_slide_angle", dlg.edits)
        dlg._accept()
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.assertEqual(dlg.result_meta["main_slide_angle"], "")

        dlg2 = self._dlg()
        dlg2.edits["main_slide_angle"].setText("235°")
        dlg2._accept()
        self.assertEqual(dlg2.result(), QDialog.Accepted)
        self.assertEqual(dlg2.result_meta["main_slide_angle"], "235")

        dlg3 = self._dlg()
        dlg3.edits["main_slide_angle"].setText("235.5")
        dlg3._accept()
        self.assertEqual(dlg3.result_meta["main_slide_angle"], "235.5")

    def test_invalid_angle_rejected(self):
        for bad in ("abc", "-10", "361", "nan"):
            dlg = self._dlg()
            dlg.edits["main_slide_angle"].setText(bad)
            calls = []
            with patch("ui.dialogs.QMessageBox.warning",
                       side_effect=lambda parent, title, text: calls.append((title, text))):
                dlg._accept()
            self.assertTrue(calls, bad)
            self.assertNotEqual(dlg.result(), QDialog.Accepted, bad)
            self.assertIn("主滑方向", calls[0][0] + calls[0][1])



class MarqueeAndComboMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)

    def test_marquee_scrolls_only_when_text_overflows(self):
        long_text = "这是一个非常非常长的JC点组合名称用于验证滚动播放"
        label = MarqueeLabel(long_text)
        label.setFixedSize(80, 24)
        label.show()
        self.app.processEvents()
        self.assertTrue(label.should_scroll)
        self.assertTrue(label.is_scrolling())
        before = label.scroll_offset
        label.advance(7)
        total = QFontMetrics(label.font()).horizontalAdvance(long_text) + 36.0
        self.assertAlmostEqual(label.scroll_offset, (before + 7) % total, places=6)
        self.assertNotEqual(label.scroll_offset, before)
        label.hide()
        self.assertFalse(label.is_scrolling())
        self.assertEqual(label.scroll_offset, 0.0)

        short = MarqueeLabel("组合（1）")
        short.setFixedSize(240, 24)
        short.show()
        self.app.processEvents()
        self.assertFalse(short.should_scroll)
        self.assertFalse(short.is_scrolling())
        short.advance(5)
        self.assertEqual(short.scroll_offset, 0.0)
        short.hide()

    def test_combo_menu_item_tooltip_check_and_long_name_scroll(self):
        long_name = "包含很多监测点的超长名称组合用于测试从右向左滚动播放效果"
        item = ComboMenuItem(long_name, tooltip="组合备注说明", checked=True)
        self.assertEqual(item.text(), long_name)
        self.assertEqual(item.toolTip(), "组合备注说明")
        self.assertTrue(item.isChecked())
        self.assertEqual(item.label.toolTip(), "组合备注说明")
        item.show()
        self.app.processEvents()
        self.assertTrue(item.label.should_scroll)
        self.assertTrue(item.label.is_scrolling())
        self.assertEqual(item.width(), 248)
        item.setChecked(False)
        self.assertFalse(item.isChecked())
        item.hide()

        clicked = []
        item.clicked.connect(lambda: clicked.append(1))
        item.clicked.emit()
        self.assertEqual(clicked, [1])


class PointComboDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)

    def test_accept_saves_name_note_and_selected_points(self):
        dlg = PointComboDialog(None, ["JC12", "JC2", "JC1"], ["已有组合"])
        self.assertEqual(list(dlg.boxes.keys()), ["JC1", "JC2", "JC12"])
        dlg.name_edit.setText("  组合（1）  ")
        dlg.note_edit.setText(" 第一条备注 ")
        dlg.boxes["JC1"].setChecked(True)
        dlg.boxes["JC12"].setChecked(True)
        dlg._accept()
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.assertEqual(dlg.result_name, "组合（1）")
        self.assertEqual(dlg.result_note, "第一条备注")
        self.assertEqual(dlg.result_points, ["JC1", "JC12"])

    def test_invalid_name_duplicate_and_empty_points_rejected(self):
        for name, checked in (("   ", ["JC1"]), ("已有组合", ["JC1"]), ("新组合", [])):
            dlg = PointComboDialog(None, ["JC1", "JC2"], ["已有组合"])
            dlg.name_edit.setText(name)
            for pt in checked:
                dlg.boxes[pt].setChecked(True)
            calls = []
            with patch("ui.dialogs.QMessageBox.warning",
                       side_effect=lambda parent, title, text: calls.append((title, text))):
                dlg._accept()
            self.assertTrue(calls)
            self.assertNotEqual(dlg.result(), QDialog.Accepted)


if __name__ == "__main__":
    unittest.main()

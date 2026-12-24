# -*- coding: utf-8 -*-
"""界面交互冒烟测试：不进入模态事件循环，弹窗以桩替代，验证按钮背后的完整业务链路。

使用离屏平台运行，避免测试时弹出窗口；如本机无 offscreen 插件会自动回退。
"""
import datetime as dt
import math
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QItemSelectionModel, QModelIndex
from PyQt5.QtGui import QFont, QImage
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox

from ui.styles import QSS

from core.calculator import CalcEngine
from core.db import ProjectDB
import ui.main_window as mw
from ui.dialogs import (
    AnomalyNoteDialog,
    ChartExportDialog,
    ErrorListDialog,
    ExportDialog,
    MissingPolicyDialog,
    PointComboManagerDialog,
    ReportDoneDialog,
    RoundConflictDialog,
    SettingsDialog,
)
from tests.test_importer import build_xlsx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "samples", "示例监测数据.xlsx")

CALLS = []


def _info(parent, title, text, *a, **k):
    CALLS.append(("info", title, text)); return QMessageBox.Ok


def _warn(parent, title, text, *a, **k):
    CALLS.append(("warn", title, text)); return QMessageBox.Ok


def _crit(parent, title, text, *a, **k):
    CALLS.append(("crit", title, text)); return QMessageBox.Ok


def _question(parent, title, text, *a, **k):
    CALLS.append(("question", title, text)); return QMessageBox.Yes


def last_call(pred):
    for c in reversed(CALLS):
        if pred(c):
            return c
    return None


def _fmt_num(v):
    s = f"{float(v):.10f}".rstrip("0").rstrip(".")
    return s if s and s != "-0" else "0"


class Ctl:
    def __init__(self):
        self.closed = []

    def on_window_closed(self, win):
        self.closed.append(win)

    def recent_paths(self):
        return []


class UIFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setFont(QFont("Microsoft YaHei UI", 9))
        cls.app.setStyleSheet(QSS)
        cls._orig_msg = (
            QMessageBox.information, QMessageBox.warning,
            QMessageBox.critical, QMessageBox.question,
        )
        QMessageBox.information = staticmethod(_info)
        QMessageBox.warning = staticmethod(_warn)
        QMessageBox.critical = staticmethod(_crit)
        QMessageBox.question = staticmethod(_question)

    @classmethod
    def tearDownClass(cls):
        (QMessageBox.information, QMessageBox.warning,
         QMessageBox.critical, QMessageBox.question) = cls._orig_msg

    def setUp(self):
        CALLS.clear()
        self.tmp = tempfile.mkdtemp(prefix="jcui_")
        self.db_path = os.path.join(self.tmp, "测试工程.db")
        db = ProjectDB.create(self.db_path, "测试工程")
        db.close()
        self.ctl = Ctl()
        self.win = mw.MainWindow(self.db_path, self.ctl)
        self.win.show()
        for _ in range(10):
            self.app.processEvents()

    def tearDown(self):
        try:
            self.win.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _import(self, path):
        orig = QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (path, "Excel"))
        try:
            self.win.action_import_table()
        finally:
            QFileDialog.getOpenFileName = orig

    def test_export_button_generates_report(self):
        """回归：点击“生成监测报表…”→ 确认输出范围 → 生成报表，不应抛异常/闪退。"""
        win = self.win
        orig_miss = MissingPolicyDialog.exec_
        MissingPolicyDialog.exec_ = lambda dlg: (setattr(dlg, "policy", "carry"), QDialog.Accepted)[1]
        try:
            self._import(SAMPLE)
        finally:
            MissingPolicyDialog.exec_ = orig_miss
        seen = {}

        def exp_exec(dlg):
            seen["max_round"] = dlg.max_round
            seen["path"] = dlg.path_edit.text()
            dlg._accept()
            return dlg.result()

        orig_exp, orig_done = ExportDialog.exec_, ReportDoneDialog.exec_
        ExportDialog.exec_ = exp_exec
        ReportDoneDialog.exec_ = lambda dlg: (CALLS.append(("done", dlg.path)), QDialog.Accepted)[1]
        try:
            CALLS.clear()
            win.export_page._open_dialog()
        finally:
            ExportDialog.exec_, ReportDoneDialog.exec_ = orig_exp, orig_done
        self.assertEqual(seen.get("max_round"), 84)
        self.assertTrue(os.path.isfile(seen["path"]), seen.get("path"))
        done = last_call(lambda x: x[0] == "done")
        self.assertIsNotNone(done)
        self.assertEqual(done[1], os.path.abspath(seen["path"]))
        import openpyxl
        wb = openpyxl.load_workbook(seen["path"], read_only=True)
        self.assertEqual(wb.sheetnames, ["水平位移监测报表", "竖向位移监测报表"])
        wb.close()

    def test_chart_page_tab_order_angle_realtime_and_export(self):
        """变化曲线图：位于计算核对与报表输出之间；主滑方向校验、实时勾选与自定义图名导出。"""
        win = self.win
        labels = [win.tabs.tabText(i) for i in range(win.tabs.count())]
        self.assertEqual(labels, ["工程概览", "数据汇总", "计算核对", "变化曲线图", "报表输出"])
        self.assertEqual(win.tabs.currentIndex(), 0)
        # 初始未设置主滑方向
        self.assertIn("未设置", win.overview_page.cards["main_slide"].text())

        h = {
            "JC1": {1: (100.0000, 200.0000), 2: (100.0010, 200.0020), 3: (100.0030, 200.0040)},
            "JC2": {1: (101.0000, 201.0000), 2: (101.0020, 201.0010), 3: (101.0050, 201.0030)},
            "JC3": {2: (102.0000, 202.0000), 3: (102.0010, 202.0040)},
        }
        v = {
            "JC1": {1: 50.0000, 2: 49.9980, 3: 49.9960},
            "JC2": {1: 60.0000, 2: 59.9990, 3: 59.9950},
            "JC3": {2: 30.0000, 3: 30.0020},
        }
        f = os.path.join(self.tmp, "chartdata.xlsx")
        build_xlsx(f, h, v, {1: dt.date(2025, 1, 1)}, n_obs=3, start_round=1)
        self._import(f)
        self.assertEqual(win.tabs.count(), 5)

        win.show_tab(3)
        for _ in range(8):
            self.app.processEvents()
        cp = win.chart_page
        hp, vp = cp.h_panel, cp.v_panel
        self.assertEqual([cp.tabs.tabText(i) for i in range(cp.tabs.count())],
                         ["水平位移变化曲线", "竖向位移变化曲线"])
        # 水平曲线未设置主滑方向不可绘制，导出按钮禁用；竖向曲线不受影响
        self.assertIn("未设置主滑方向", hp.data.error)
        self.assertFalse(hp.export_btn.isEnabled())
        self.assertFalse(vp.data.error)
        # 竖向曲线纵轴按数据自适应：上限 > 0 且为 10 的倍数，刻度含 0 与正刻度
        self.assertGreater(vp.data.y_upper, 0.0)
        self.assertEqual(vp.data.y_upper % 10.0, 0.0)
        self.assertIn(0.0, vp.data.y_ticks)
        self.assertTrue(any(t > 0 for t in vp.data.y_ticks))
        self.assertEqual([s.point for s in vp.data.series], ["JC1", "JC2", "JC3"])
        self.assertEqual(vp.data.start_date, dt.date(2025, 1, 1))
        self.assertEqual(vp.data.x_ticks[0].label, "2025/01/01")

        # 工程设置填写主滑方向后才能计算并绘制水平曲线
        def settings_exec(dlg):
            dlg.edits["main_slide_angle"].setText("235")
            dlg._accept()
            return dlg.result()

        orig_s = SettingsDialog.exec_
        SettingsDialog.exec_ = settings_exec
        try:
            win.open_settings()
        finally:
            SettingsDialog.exec_ = orig_s
        self.assertEqual(win.meta["main_slide_angle"], "235")
        self.assertIn("235", win.overview_page.cards["main_slide"].text())
        win.show_tab(3)
        for _ in range(8):
            self.app.processEvents()
        self.assertFalse(hp.data.error)
        self.assertEqual(len(hp._boxes), 3)
        self.assertEqual({s.point for s in hp.data.series}, {"JC1", "JC2", "JC3"})
        r2 = next(r for r in win.engine.h_block(2).results if r.point == "JC1")
        self.assertAlmostEqual(r2.proj, 1.0 * math.cos(math.radians(235.0))
                               + 2.0 * math.sin(math.radians(235.0)), places=9)

        # 实时勾选：取消 JC2 → 立即只剩 JC1、JC3；再勾回恢复
        hp._boxes["JC2"].setChecked(False)
        self.app.processEvents()
        self.assertEqual([s.point for s in hp.data.series], ["JC1", "JC3"])
        self.assertIn("已选 2 个点", hp.count_label.text())
        self.assertTrue(hp.export_btn.isEnabled())
        hp._boxes["JC2"].setChecked(True)
        self.app.processEvents()
        self.assertEqual({s.point for s in hp.data.series}, {"JC1", "JC2", "JC3"})
        # 清空/全选
        hp._clear_all()
        self.assertFalse(hp.data.has_data)
        self.assertFalse(hp.export_btn.isEnabled())
        hp._select_all()
        self.assertTrue(hp.data.has_data)

        # 输出曲线图：弹窗自定义图名，与导出图片标题同步
        out_h = os.path.join(self.tmp, "自定义水平曲线.png")
        seen = {}

        def export_exec(dlg):
            seen["default_title"] = dlg.title_edit.text()
            seen["auto_path"] = dlg.path_edit.text()
            dlg.title_edit.setText("自定义水平曲线标题")
            dlg._on_title_edited("自定义水平曲线标题")
            seen["synced_path"] = dlg.path_edit.text()
            dlg.path_edit.setText(out_h)
            dlg._on_path_edited(out_h)
            dlg._accept()
            return dlg.result()

        orig_e = ChartExportDialog.exec_
        ChartExportDialog.exec_ = export_exec
        try:
            CALLS.clear()
            hp._open_export_dialog()
        finally:
            ChartExportDialog.exec_ = orig_e
        self.assertEqual(seen.get("default_title"), "水平位移变化曲线图")
        self.assertTrue(seen.get("auto_path", "").endswith("_水平位移变化曲线图.png"))
        self.assertTrue(seen.get("synced_path", "").endswith("_自定义水平曲线标题.png"))
        self.assertTrue(os.path.isfile(out_h))
        img = QImage(out_h)
        self.assertEqual((img.width(), img.height()), (1600, 1000))
        # 图片非空白（存在非白像素）
        non_white = 0
        for yy in range(0, img.height(), 20):
            for xx in range(0, img.width(), 20):
                c = img.pixelColor(xx, yy)
                if c.red() < 250 or c.green() < 250 or c.blue() < 250:
                    non_white += 1
        self.assertGreater(non_white, 5)
        self.assertEqual(hp.current_title, "自定义水平曲线标题")
        self.assertEqual(hp.data.title, "自定义水平曲线标题")
        done = last_call(lambda x: x[0] == "info" and x[1] == "输出完成")
        self.assertIsNotNone(done, CALLS)
        self.assertIn("自定义水平曲线标题", done[2])
        self.assertIn(out_h, done[2])

        # 竖向曲线导出（纵轴按数据自适应）且使用独立自定义图名
        out_v = os.path.join(self.tmp, "竖向曲线.jpg")
        seen_v = {}

        def export_v_exec(dlg):
            seen_v["default_title"] = dlg.title_edit.text()
            dlg.title_edit.setText("竖向自定义标题")
            dlg._on_title_edited("竖向自定义标题")
            dlg.path_edit.setText(out_v)
            dlg._on_path_edited(out_v)
            dlg._accept()
            return dlg.result()

        ChartExportDialog.exec_ = export_v_exec
        try:
            CALLS.clear()
            vp._open_export_dialog()
        finally:
            ChartExportDialog.exec_ = orig_e
        self.assertEqual(seen_v.get("default_title"), "竖向位移变化曲线图")
        self.assertTrue(os.path.isfile(out_v))
        self.assertEqual(vp.current_title, "竖向自定义标题")
        self.assertEqual(vp.data.title, "竖向自定义标题")
        self.assertGreater(vp.data.y_upper, 0.0)
        self.assertEqual(vp.data.y_upper % 10.0, 0.0)
        self.assertIn(0.0, vp.data.y_ticks)
        self.assertTrue(any(t > 0 for t in vp.data.y_ticks))
        img_v = QImage(out_v)
        self.assertFalse(img_v.isNull())
        self.assertEqual((img_v.width(), img_v.height()), (1600, 1000))

    def test_split_and_duplicate_import_flow(self):
        """分段提交：先导入第1~2次，再导入第3~4次；再重复提交完整1~4次，期次不累加。"""
        h_all = {
            "JC1": {k: (100 + 0.002 * k, 200 + 0.001 * k) for k in range(1, 5)},
            "JC2": {k: (110 + 0.003 * k, 210 + 0.002 * k) for k in range(1, 5)},
            "JC3": {k: (120 + 0.004 * k, 220 + 0.003 * k) for k in (3, 4)},
        }
        v_all = {
            "JC1": {k: 50 - 0.002 * k for k in range(1, 5)},
            "JC2": {k: 40 - 0.003 * k for k in range(1, 5)},
            "JC3": {k: 30 - 0.004 * k for k in (3, 4)},
        }
        part1 = os.path.join(self.tmp, "part1.xlsx")
        part2 = os.path.join(self.tmp, "part2.xlsx")
        full = os.path.join(self.tmp, "full.xlsx")
        d0 = dt.date(2025, 3, 1)
        build_xlsx(part1,
                   {"JC1": h_all["JC1"], "JC2": h_all["JC2"], "JC3": {}},
                   {"JC1": v_all["JC1"], "JC2": v_all["JC2"], "JC3": {}},
                   {1: d0}, n_obs=2, start_round=1)
        build_xlsx(part2,
                   {"JC1": {k: h_all["JC1"][k] for k in (3, 4)},
                    "JC2": {k: h_all["JC2"][k] for k in (3, 4)},
                    "JC3": h_all["JC3"]},
                   {"JC1": {k: v_all["JC1"][k] for k in (3, 4)},
                    "JC2": {k: v_all["JC2"][k] for k in (3, 4)},
                    "JC3": v_all["JC3"]},
                   {3: dt.date(2025, 3, 3)}, n_obs=2, start_round=3)
        build_xlsx(full, h_all, v_all, {1: d0}, n_obs=4, start_round=1)
        win = self.win
        e = win.engine
        self.assertEqual(e.stats()["h_rounds"], 0)

        # 第一次：第1~2次
        CALLS.clear()
        self._import(part1)
        c = last_call(lambda x: x[0] == "info" and x[1] == "检测到观测次数")
        self.assertIsNotNone(c, CALLS)
        self.assertIn("已检测到 2 次观测", c[2])
        self.assertIn("水平位移监测数据：2 次观测，2 个监测点", c[2])
        e = win.engine
        self.assertEqual((e.stats()["h_rounds"], e.stats()["v_rounds"], e.stats()["points"]),
                         (2, 2, 2))
        self.assertEqual((e.h_max_obs, e.v_max_obs), (2, 2))
        self.assertEqual(win.data_page.h_table.columnCount(), 1 + 2 * 2)
        self.assertEqual(win.data_page.date_table.rowCount(), 2)

        # 第二次：第3~4次（分段提交），识别为第3次起新增点并追加到已有工程
        CALLS.clear()
        self._import(part2)
        c = last_call(lambda x: x[0] == "info" and x[1] == "检测到观测次数")
        self.assertIsNotNone(c, CALLS)
        self.assertIn("已检测到第3～4次观测（共 2 期）", c[2])
        self.assertIn("当前工程已录入 2 期观测（第1～2次）", c[2])
        self.assertIn("新增 2 期", c[2])
        np = last_call(lambda x: x[0] == "info" and x[1] == "发现新增监测点")
        self.assertIsNotNone(np)
        self.assertIn("于第3次检测开始，新增JC3（水平位移、竖向位移）", np[2])
        q = last_call(lambda x: x[0] == "question" and x[1] == "导入确认")
        self.assertIsNotNone(q)
        self.assertIn("新增 2 期观测", q[2])
        self.assertNotIn("覆盖现有全部", q[2])
        e = win.engine
        st = e.stats()
        self.assertEqual((st["h_rounds"], st["v_rounds"], st["points"]), (4, 4, 3))
        self.assertEqual(e.points, ["JC1", "JC2", "JC3"])
        self.assertEqual(e.dates.get(3), "2025-03-03")
        self.assertAlmostEqual(e.h_data["JC3"][3][0], 120.012, places=6)
        self.assertIn("新增 2 期", win.statusBar().currentMessage())
        self.assertEqual(win.data_page.h_table.columnCount(), 1 + 2 * 4)
        self.assertEqual(win.data_page.date_table.rowCount(), 4)

        # 第三次：重复提交完整 1~4 次 —— 数据逐项一致，不叠加为 8 期且不写入
        CALLS.clear()
        self._import(full)
        c = last_call(lambda x: x[0] == "info" and x[1] == "检测到观测次数")
        self.assertIn("当前工程已录入 4 期观测（第1～4次）", c[2])
        self.assertIn("4 期与已有期次重复（逐项比对完全一致）", c[2])
        self.assertIn("导入后工程共 4 期观测", c[2])
        rep = last_call(lambda x: x[0] == "info" and x[1] == "重复提交检查")
        self.assertIsNotNone(rep, CALLS)
        self.assertIn("4 期与已有期次重复提交", rep[2])
        self.assertIn("不会重复累加", rep[2])
        self.assertIn("不写入任何数据", rep[2])
        self.assertIsNone(last_call(lambda x: x[0] == "question" and x[1] == "导入确认"))
        e = win.engine
        st = e.stats()
        self.assertEqual((st["h_rounds"], st["v_rounds"], st["points"]), (4, 4, 3))
        self.assertEqual((e.h_max_obs, e.v_max_obs), (4, 4))
        self.assertEqual(e.h_rounds, [1, 2, 3, 4])
        self.assertIn("不会重复累加", win.statusBar().currentMessage())
        hcount = win.db.conn.execute("SELECT COUNT(*) FROM h_values").fetchone()[0]
        vcount = win.db.conn.execute("SELECT COUNT(*) FROM v_values").fetchone()[0]
        self.assertEqual((hcount, vcount), (10, 10))

    def test_duplicate_conflict_dialog_keep_then_overwrite_ui_flow(self):
        """重复期次字段不一致：先提示具体期次与字段；选择前不写入；保留/覆盖逐步验证。"""
        win = self.win
        h_all = {
            "JC1": {k: (100 + 0.002 * k, 200 + 0.001 * k) for k in range(1, 5)},
            "JC2": {k: (110 + 0.003 * k, 210 + 0.002 * k) for k in range(1, 5)},
            "JC3": {k: (120 + 0.004 * k, 220 + 0.003 * k) for k in (3, 4)},
        }
        v_all = {
            "JC1": {k: 50 - 0.002 * k for k in range(1, 5)},
            "JC2": {k: 40 - 0.003 * k for k in range(1, 5)},
            "JC3": {k: 30 - 0.004 * k for k in (3, 4)},
        }
        base_file = os.path.join(self.tmp, "base.xlsx")
        d0 = dt.date(2025, 3, 1)
        build_xlsx(base_file, h_all, v_all, {1: d0}, n_obs=4, start_round=1)
        orig_miss = MissingPolicyDialog.exec_
        MissingPolicyDialog.exec_ = lambda dlg: (setattr(dlg, "policy", "carry"), QDialog.Accepted)[1]
        try:
            self._import(base_file)
            e = win.engine
            self.assertEqual((e.h_max_obs, e.v_max_obs), (4, 4))
            win.db.set_mark("H", 2, "JC3", "原有标记")
            baseline = (win.db.load_h_raw(), win.db.load_v_raw(), win.db.db_dates())

            # 冲突文件：新增第5次；第2次 JC1 X 改动；第4次 JC2 竖向留空（原值待清除）
            h5 = {pt: {k: h_all[pt][k] for k in h_all[pt]} for pt in h_all}
            v5 = {pt: {k: v_all[pt][k] for k in v_all[pt]} for pt in v_all}
            for pt in ("JC1", "JC2"):
                h5[pt][5] = (h_all[pt][4][0] + 0.01, h_all[pt][4][1] + 0.01)
                v5[pt][5] = v_all[pt][4] - 0.002
            h5["JC3"][5] = (h_all["JC3"][4][0] + 0.01, h_all["JC3"][4][1] + 0.01)
            v5["JC3"][5] = v_all["JC3"][4] - 0.002
            h5["JC1"][2] = (h_all["JC1"][2][0] + 0.5, h_all["JC1"][2][1])
            v5["JC2"].pop(4)
            conflict_file = os.path.join(self.tmp, "conflict5.xlsx")
            build_xlsx(conflict_file, h5, v5, {1: d0}, n_obs=5, start_round=1)

            seen = {}

            def dialog_exec(dlg):
                # 用户作出选择前，数据库内容必须与导入前完全一致
                seen["before_choice"] = (
                    win.db.load_h_raw(), win.db.load_v_raw(), win.db.db_dates())
                seen["rounds"] = list(dlg.conflict_rounds)
                seen["rows"] = list(dlg.detail_rows)
                seen["choice_before"] = dlg.choice
                dlg._choose_keep()
                return dlg.result()

            orig_dlg = RoundConflictDialog.exec_
            RoundConflictDialog.exec_ = dialog_exec
            try:
                CALLS.clear()
                self._import(conflict_file)
            finally:
                RoundConflictDialog.exec_ = orig_dlg
            self.assertEqual(seen.get("before_choice"), baseline)
            self.assertEqual(seen.get("rounds"), [2, 4])
            self.assertIsNone(seen.get("choice_before"))
            rows = seen.get("rows") or []
            self.assertIn(("第2次", "水平位移 X", "JC1",
                           _fmt_num(h_all["JC1"][2][0]), _fmt_num(h_all["JC1"][2][0] + 0.5)), rows)
            self.assertIn(("第4次", "竖向位移 H", "JC2",
                           _fmt_num(v_all["JC2"][4]), "（无值）"), rows)
            det = last_call(lambda x: x[0] == "info" and x[1] == "检测到观测次数")
            self.assertIn("数据不一致 2 期", det[2])
            self.assertIsNone(last_call(lambda x: x[0] == "question" and x[1] == "导入确认"))
            e = win.engine
            self.assertEqual((e.h_max_obs, e.v_max_obs), (5, 5))
            # 保留原本数据：第2次、第4次原值不变；新增第5次已导入；标记保留
            self.assertAlmostEqual(e.h_data["JC1"][2][0], h_all["JC1"][2][0], places=6)
            self.assertAlmostEqual(e.v_data["JC2"][4], v_all["JC2"][4], places=6)
            self.assertAlmostEqual(e.h_data["JC1"][5][0], h5["JC1"][5][0], places=6)
            self.assertAlmostEqual(e.v_data["JC3"][5], v5["JC3"][5], places=6)
            self.assertEqual(win.db.get_marks(), {("H", 2, "JC3"): "原有标记"})
            status = win.statusBar().currentMessage()
            self.assertIn("保留 2 期原本数据", status)
            self.assertIn("新增 1 期", status)

            # 再次提交同一冲突文件，选择“将最新数据写入覆盖原本数据”
            # 此时第5次已存在且一致；仅冲突期次2、4被覆盖，标记与其余期次保留
            state_after_keep = (win.db.load_h_raw(), win.db.load_v_raw(), win.db.db_dates())

            def dialog_overwrite(dlg):
                seen["before_overwrite"] = (
                    win.db.load_h_raw(), win.db.load_v_raw(), win.db.db_dates())
                seen["rounds2"] = list(dlg.conflict_rounds)
                dlg._choose_overwrite()
                return dlg.result()

            RoundConflictDialog.exec_ = dialog_overwrite
            try:
                CALLS.clear()
                self._import(conflict_file)
            finally:
                RoundConflictDialog.exec_ = orig_dlg
            self.assertEqual(seen.get("before_overwrite"), state_after_keep)
            self.assertEqual(seen.get("rounds2"), [2, 4])
            e = win.engine
            self.assertAlmostEqual(e.h_data["JC1"][2][0], h_all["JC1"][2][0] + 0.5, places=6)
            self.assertNotIn(4, e.v_data.get("JC2", {}))
            self.assertIn(5, e.h_data["JC1"])
            self.assertEqual(e.dates.get(4), "2025-03-04")
            self.assertEqual(win.db.get_marks(), {("H", 2, "JC3"): "原有标记"})
            status = win.statusBar().currentMessage()
            self.assertIn("按所选覆盖 2 期不一致重复数据", status)
            self.assertIn("3 期重复提交数据一致（未重复累加）", status)
        finally:
            MissingPolicyDialog.exec_ = orig_miss

    def test_identical_duplicates_with_new_rounds_prompts_no_accumulation(self):
        """重复期次全部一致且另有新增期次：确认提示“不会重复累加”，仅导入新增期次。"""
        win = self.win
        h = {"JC1": {k: (100 + 0.001 * k, 200 + 0.001 * k) for k in (1, 2, 3)}}
        v = {"JC1": {k: 50 - 0.001 * k for k in (1, 2, 3)}}
        d0 = dt.date(2025, 3, 1)
        f1 = os.path.join(self.tmp, "n1.xlsx")
        build_xlsx(f1, h, v, {1: d0}, n_obs=3, start_round=1)
        self._import(f1)
        self.assertEqual((win.engine.h_max_obs, win.engine.v_max_obs), (3, 3))

        h2 = {"JC1": dict(h["JC1"])}
        h2["JC1"][4] = (100.004, 200.004)
        v2 = {"JC1": dict(v["JC1"])}
        v2["JC1"][4] = 49.996
        f2 = os.path.join(self.tmp, "n2.xlsx")
        build_xlsx(f2, h2, v2, {1: d0}, n_obs=4, start_round=1)
        CALLS.clear()
        self._import(f2)
        q = last_call(lambda x: x[0] == "question" and x[1] == "导入确认")
        self.assertIsNotNone(q, CALLS)
        self.assertIn("3 期与已有期次重复，数据逐项比对完全一致，不会重复累加", q[2])
        self.assertIn("新增 1 期观测", q[2])
        self.assertIn("导入完成后工程共 4 期观测", q[2])
        e = win.engine
        self.assertEqual((e.h_max_obs, e.v_max_obs), (4, 4))
        self.assertAlmostEqual(e.h_data["JC1"][4][0], 100.004, places=6)
        self.assertAlmostEqual(e.v_data["JC1"][4], 49.996, places=6)
        self.assertEqual(win.db.conn.execute("SELECT COUNT(*) FROM h_values").fetchone()[0], 4)
        status = win.statusBar().currentMessage()
        self.assertIn("新增 1 期", status)
        self.assertIn("3 期重复提交数据一致（未重复累加）", status)

    def test_conflict_only_keep_cancels_write_ui(self):
        """仅有不一致重复期次且选择保留：提示后不写入任何数据。"""
        win = self.win
        h = {"JC1": {k: (100 + 0.001 * k, 200 + 0.001 * k) for k in (1, 2, 3)}}
        v = {"JC1": {k: 50 - 0.001 * k for k in (1, 2, 3)}}
        d0 = dt.date(2025, 3, 1)
        f1 = os.path.join(self.tmp, "c1.xlsx")
        build_xlsx(f1, h, v, {1: d0}, n_obs=3, start_round=1)
        self._import(f1)
        baseline = (win.db.load_h_raw(), win.db.load_v_raw(), win.db.db_dates())
        h2 = {"JC1": dict(h["JC1"])}
        h2["JC1"][2] = (h["JC1"][2][0] + 1.0, h["JC1"][2][1])
        f2 = os.path.join(self.tmp, "c2.xlsx")
        build_xlsx(f2, h2, v, {1: d0}, n_obs=3, start_round=1)

        def dialog_exec(dlg):
            dlg._choose_keep()
            return dlg.result()

        orig_dlg = RoundConflictDialog.exec_
        RoundConflictDialog.exec_ = dialog_exec
        try:
            CALLS.clear()
            self._import(f2)
        finally:
            RoundConflictDialog.exec_ = orig_dlg
        info = last_call(lambda x: x[0] == "info" and x[1] == "已保留原本数据")
        self.assertIsNotNone(info, CALLS)
        self.assertIn("未写入或覆盖任何数据", info[2])
        self.assertEqual((win.db.load_h_raw(), win.db.load_v_raw(), win.db.db_dates()), baseline)
        self.assertIn("未变更工程数据", win.statusBar().currentMessage())

    def test_full_interaction_flow(self):
        win = self.win
        self.assertEqual(win.overview_page.cards["name"].text(), "测试工程")

        # ---------- 导入示例表格（缺失策略对话框选“延续上次”）
        def miss_exec(dlg):
            dlg.policy = "carry"
            return QDialog.Accepted

        orig = MissingPolicyDialog.exec_
        MissingPolicyDialog.exec_ = miss_exec
        try:
            self._import(SAMPLE)
        finally:
            MissingPolicyDialog.exec_ = orig
        c = last_call(lambda x: x[0] == "info" and x[1] == "检测到观测次数")
        self.assertIsNotNone(c, CALLS)
        self.assertIn("已检测到 84 次观测", c[2])
        self.assertIn("水平位移监测数据：84 次观测，26 个监测点", c[2])
        nc = last_call(lambda x: x[0] == "info" and x[1] == "发现新增监测点")
        self.assertIsNotNone(nc)
        self.assertIn("于第12次检测开始，新增JC17、JC18、JC19、JC20", nc[2])
        e = win.engine
        st = e.stats()
        self.assertEqual((st["h_rounds"], st["v_rounds"], st["points"],
                          st["h_missing"], st["v_missing"]), (84, 84, 26, 4, 4))
        self.assertEqual(win.data_page.h_table.columnCount(), 1 + 2 * 84)
        self.assertEqual(win.data_page.h_table.rowCount(), 26)
        self.assertEqual(win.data_page.date_table.rowCount(), 84)
        self.assertEqual(win.tabs.currentIndex(), 1)
        win.overview_page.refresh()
        self.assertIn("84 次", win.overview_page.cards["h_rounds"].text())
        self.assertIn("水平缺失 4 格", win.overview_page.cards["missing"].text())

        # ---------- 非法表格被拦截且不破坏现有数据
        bad_xlsx = os.path.join(self.tmp, "bad.xlsx")
        build_xlsx(bad_xlsx,
                   {"JC1": {1: ("100.0", "200.0"), 2: ("100.0a", "200.0"), 3: ("100.1", "200.1")}},
                   {"JC1": {1: "50.0", 2: "49.9", 3: "49.8"}},
                   {1: dt.date(2025, 1, 1)})
        captured = {}

        def err_exec(dlg):
            t = dlg.findChild(type(win.data_page.date_table))
            captured["rows"] = [tuple(t.item(r, c).text() for c in range(t.columnCount()))
                                for r in range(t.rowCount())]
            return QDialog.Accepted

        orig_e = ErrorListDialog.exec_
        ErrorListDialog.exec_ = err_exec
        try:
            self._import(bad_xlsx)
        finally:
            ErrorListDialog.exec_ = orig_e
        self.assertTrue(captured.get("rows"), captured)
        self.assertEqual(captured["rows"][0][1], "D4")
        self.assertIn("“a”", captured["rows"][0][5])
        self.assertEqual(win.engine.stats()["h_rounds"], 84)

        # ---------- 表头正常但没有任何数据的空表：不执行覆盖
        empty_xlsx = os.path.join(self.tmp, "empty.xlsx")
        build_xlsx(empty_xlsx, {}, {}, {1: dt.date(2025, 1, 1)})
        CALLS.clear()
        self._import(empty_xlsx)
        self.assertTrue(any(x[0] == "warn" and x[1] == "无法导入" for x in CALLS), CALLS)
        self.assertEqual(win.engine.stats()["h_rounds"], 84)

        # ---------- 手动输入第 85 次观测（已有点留空=缺失，新增 JC27）
        def manual_exec(dlg):
            dlg.table.item(0, 1).setText("3518400.6000")
            dlg.table.item(0, 2).setText("408149.5700")
            dlg.table.item(0, 3).setText("520.1000")
            dlg.count_spin.setValue(1)
            dlg._add_new_rows()
            r = dlg.table.rowCount() - 1
            assert dlg.table.item(r, 0).text() == "JC27"
            dlg.table.item(r, 1).setText("3518800.0000")
            dlg.table.item(r, 2).setText("408500.0000")
            dlg.table.item(r, 3).setText("530.0000")
            CALLS.append(("manual_dialog", dlg.next_round))
            dlg._accept()
            return dlg.result()

        orig_m = mw.ManualInputDialog.exec_
        mw.ManualInputDialog.exec_ = manual_exec
        try:
            CALLS.clear()
            win.action_manual_input()
        finally:
            mw.ManualInputDialog.exec_ = orig_m
        self.assertTrue(any(x[0] == "manual_dialog" and x[1] == 85 for x in CALLS))
        q = last_call(lambda x: x[0] == "question" and x[1] == "确认缺失")
        self.assertIsNotNone(q)
        self.assertIn("JC2", q[2])
        e = win.engine
        self.assertEqual((e.h_max_obs, e.v_max_obs), (85, 85))
        self.assertIn("JC27", e.points)
        self.assertEqual(e.h_starts["JC27"], 85)
        b85 = e.h_block(85)
        r27 = next(x for x in b85.results if x.point == "JC27")
        self.assertEqual(r27.status, "new")
        r1 = next(x for x in b85.results if x.point == "JC1")
        self.assertEqual(r1.status, "ok")
        self.assertAlmostEqual(r1.cum_x, 1000 * (3518400.6 - 3518400.5933), places=6)
        r2 = next(x for x in b85.results if x.point == "JC2")
        self.assertEqual(r2.status, "carried")

        # ---------- 数据汇总：单元格编辑 / 非法回退 / 日期编辑 / 竖向表编辑
        win.show_tab(1)
        for _ in range(5):
            self.app.processEvents()
        dp = win.data_page
        it = dp.h_table.item(0, 1)
        CALLS.clear()
        it.setText("3518400.5900")
        self.assertEqual(CALLS, [])
        self.assertAlmostEqual(win.engine.h_data["JC1"][1][0], 3518400.59, places=9)
        CALLS.clear()
        it.setText("-1.5")
        self.assertEqual(it.text(), "3518400.5900")
        w = last_call(lambda x: x[0] == "warn" and x[1] == "输入不合法")
        self.assertIsNotNone(w)
        self.assertIn("JC1", w[2])
        self.assertIn("负号", w[2])
        self.assertAlmostEqual(win.engine.h_data["JC1"][1][0], 3518400.59, places=9)

        d_it = dp.date_table.item(0, 1)
        d_it.setText("2025-11-12")
        self.assertEqual(win.engine.dates[1], "2025-11-12")
        CALLS.clear()
        d_it.setText("2025-13-40")
        self.assertTrue(any(x[0] == "warn" and x[1] == "日期不合法" for x in CALLS))
        self.assertEqual(d_it.text(), "2025-11-12")

        dp.v_table.item(0, 1).setText("520.5")
        self.assertAlmostEqual(win.engine.v_data["JC1"][1], 520.5, places=9)

        # ---------- 计算核对：标记 / 取消异常
        win.show_tab(2)
        for _ in range(10):
            self.app.processEvents()
        panel = win.calc_page.h_panel
        panel.refresh(preserve=False)
        k = panel._current_round
        row = panel._row_points.index("JC1")

        def anom_exec(dlg):
            dlg.edit.setText("疑似点位扰动")
            dlg._accept()
            return QDialog.Accepted

        orig_a = AnomalyNoteDialog.exec_
        AnomalyNoteDialog.exec_ = anom_exec
        try:
            panel.table.setCurrentCell(row, 0)
            panel._mark()
            self.assertIn(("H", k, "JC1"), win.engine.marks)
            self.assertEqual(win.engine.marks[("H", k, "JC1")], "疑似点位扰动")
            st = win.engine.stats()
            self.assertEqual(win.overview_page.cards["missing"].text(),
                             f"水平缺失 {st['h_missing']} 格 / 竖向缺失 {st['v_missing']} 格；异常标记 1 处")
            note_item = panel.table.item(row, panel.table.columnCount() - 1)
            self.assertIn("异常：疑似点位扰动", note_item.text())
            self.assertIn("异常标记：JC1（疑似点位扰动）", win.engine.h_block(k).note_text)
            panel.table.setCurrentCell(row, 0)
            panel._unmark()
            self.assertNotIn(("H", k, "JC1"), win.engine.marks)
            self.assertIn("异常标记 0 处", win.overview_page.cards["missing"].text())
        finally:
            AnomalyNoteDialog.exec_ = orig_a
        CALLS.clear()
        panel.table.clearSelection()
        panel.table.selectionModel().setCurrentIndex(QModelIndex(), QItemSelectionModel.NoUpdate)
        panel._mark()
        self.assertTrue(any(x[0] == "info" for x in CALLS), CALLS)

        # ---------- 工程设置
        def settings_exec(dlg):
            dlg.edits["name"].setText("XXX治理工程（新）")
            dlg.edits["main_slide_angle"].setText("235")
            dlg.edits["weather"].setText("晴")
            dlg.edits["leader"].setText("张三")
            dlg._accept()
            return dlg.result()

        orig_s = SettingsDialog.exec_
        SettingsDialog.exec_ = settings_exec
        try:
            win.open_settings()
        finally:
            SettingsDialog.exec_ = orig_s
        self.assertEqual(win.meta["name"], "XXX治理工程（新）")
        self.assertEqual(win.project_label.text(), "XXX治理工程（新）")
        self.assertEqual(win.db.get_meta()["leader"], "张三")

        # ---------- 输出对话框范围校验
        CALLS.clear()
        ex = ExportDialog(None, "XXX治理工程（新）", self.tmp, 85,
                          set(range(1, 86)), set(range(1, 86)))
        ex.rb_custom.setChecked(True)
        ex.start_spin.setValue(20)
        ex.end_spin.setValue(10)
        ex._accept()
        self.assertNotEqual(ex.result(), QDialog.Accepted)
        self.assertTrue(any(x[0] == "warn" and x[1] == "范围有误" for x in CALLS))
        ex.start_spin.setValue(10)
        ex.end_spin.setValue(12)
        ex.path_edit.setText(os.path.join(self.tmp, "范围报表"))
        ex._accept()
        self.assertEqual(ex.result(), QDialog.Accepted)
        self.assertEqual(ex.result_range, (10, 12))
        self.assertTrue(ex.result_path.endswith("范围报表.xlsx"))

        ex2 = ExportDialog(None, "p", self.tmp, 85, {1, 2}, {1, 2})
        ex2.rb_custom.setChecked(True)
        ex2.start_spin.setValue(50)
        ex2.end_spin.setValue(60)
        ex2.path_edit.setText(os.path.join(self.tmp, "none.xlsx"))
        CALLS.clear()
        ex2._accept()
        self.assertTrue(any(x[0] == "warn" and x[1] == "范围无数据" for x in CALLS))
        self.assertNotEqual(ex2.result(), QDialog.Accepted)

        # ---------- 生成第 10~12 次报表
        out_path = os.path.join(self.tmp, "报表_10_12.xlsx")
        orig_done = ReportDoneDialog.exec_
        ReportDoneDialog.exec_ = lambda dlg: (CALLS.append(("done", dlg.path)), QDialog.Accepted)[1]
        try:
            CALLS.clear()
            win.run_export(10, 12, out_path)
        finally:
            ReportDoneDialog.exec_ = orig_done
        self.assertTrue(os.path.isfile(out_path))
        d = last_call(lambda x: x[0] == "done")
        self.assertIsNotNone(d)
        self.assertEqual(d[1], os.path.abspath(out_path))
        import openpyxl
        wb = openpyxl.load_workbook(out_path)
        self.assertEqual(wb.sheetnames, ["水平位移监测报表", "竖向位移监测报表"])
        for name, title in (("水平位移监测报表", "水平位移监测数据报表"),
                            ("竖向位移监测报表", "竖向位移监测数据报表")):
            ws = wb[name]
            rows = [r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == title]
            self.assertEqual([ws.cell(r + 1, 1).value for r in rows], [10, 11, 12], name)
        wb.close()

        # ---------- 关闭窗口回调
        self.win.close()
        self.assertIn(self.win, self.ctl.closed)

    def test_point_combos_create_select_switch_persist_and_share(self):
        """JC点自组合：管理组合弹窗新增、下拉顺序、选择/切换实时更新、H/V 共用与重开保留。"""
        win = self.win
        cp = win.chart_page
        hp, vp = cp.h_panel, cp.v_panel
        self.assertEqual(hp.combo_btn.text(), "JC点自组合")
        self.assertEqual(vp.combo_btn.text(), "JC点自组合")
        # 未创建组合时下拉菜单仅显示“管理组合”
        self.assertEqual([a.text() for a in hp.combo_menu.actions()], ["管理组合"])
        self.assertEqual([a.text() for a in vp.combo_menu.actions()], ["管理组合"])
        # 保留原有全选/清空按钮
        self.assertEqual((hp.all_btn.text(), hp.none_btn.text()), ("全选", "清空"))

        names = ["JC1", "JC2", "JC11", "JC12", "JC21", "JC22", "JC24"]
        h = {name: {1: (100.0 + i, 200.0 + i), 2: (100.0 + i + 0.01, 200.0 + i + 0.02)}
             for i, name in enumerate(names, start=1)}
        v = {name: {1: 50.0 + i, 2: 50.0 + i - 0.02}
             for i, name in enumerate(names, start=1)}
        f = os.path.join(self.tmp, "combodata.xlsx")
        build_xlsx(f, h, v, {1: dt.date(2025, 1, 1)}, n_obs=2, start_round=1)
        self._import(f)
        win.db.set_meta({"main_slide_angle": "235"})
        win.engine = CalcEngine(win.db)
        win._refresh_all_pages()
        for _ in range(5):
            self.app.processEvents()

        def create_combo(name, note, pts):
            def fake_exec(dlg):
                dlg.tabs.setCurrentIndex(1)  # 切换到“新增组合”
                dlg.add_form.name_edit.setText(name)
                dlg.add_form.note_edit.setText(note)
                for pt in pts:
                    dlg.add_form.boxes[pt].setChecked(True)
                dlg.save_add()
                return dlg.result()
            orig = PointComboManagerDialog.exec_
            PointComboManagerDialog.exec_ = fake_exec
            try:
                hp.combo_menu.actions()[0].trigger()  # 点击“管理组合”
            finally:
                PointComboManagerDialog.exec_ = orig

        create_combo("组合（1）", "组合一备注", ["JC1", "JC12", "JC21"])
        # 创建后两边菜单均按创建顺序显示：“管理组合”之后为各组合名称
        expected1 = ["管理组合", "组合（1）"]
        self.assertEqual([a.text() for a in hp.combo_menu.actions()], expected1)
        self.assertEqual([a.text() for a in vp.combo_menu.actions()], expected1)
        act1_h = hp.combo_menu.actions()[1]
        self.assertTrue(act1_h.isCheckable())
        self.assertFalse(act1_h.isChecked())
        item1_h = hp.combo_items[int(act1_h.data())]
        self.assertEqual(item1_h.toolTip(), "组合一备注")
        self.assertEqual(item1_h.label.toolTip(), "组合一备注")

        create_combo("组合（2）", "", ["JC2", "JC11", "JC22", "JC24"])
        expected2 = ["管理组合", "组合（1）", "组合（2）"]
        self.assertEqual([a.text() for a in hp.combo_menu.actions()], expected2)
        self.assertEqual([a.text() for a in vp.combo_menu.actions()], expected2)
        # 菜单重建后重新获取当前菜单项
        act1_h = hp.combo_menu.actions()[1]
        act1_v = vp.combo_menu.actions()[1]
        act2_h = hp.combo_menu.actions()[2]
        act2_v = vp.combo_menu.actions()[2]
        item2_h = hp.combo_items[int(act2_h.data())]
        self.assertEqual(item2_h.toolTip(), "")
        self.assertEqual(hp.combo_items[int(act1_h.data())].toolTip(), "组合一备注")

        # 选择组合（1）：取消已有勾选并仅勾选组合内的点，H/V 两边一致实时更新
        act1_h.trigger()
        combo1_pts = {"JC1", "JC12", "JC21"}
        self.assertEqual(cp.active_combo_id, int(act1_h.data()))
        self.assertEqual(hp._checked, combo1_pts)
        self.assertEqual(vp._checked, combo1_pts)
        self.assertEqual([s.point for s in hp.data.series], ["JC1", "JC12", "JC21"])
        self.assertEqual([s.point for s in vp.data.series], ["JC1", "JC12", "JC21"])
        for pt in names:
            self.assertEqual(hp._boxes[pt].isChecked(), pt in combo1_pts)
            self.assertEqual(vp._boxes[pt].isChecked(), pt in combo1_pts)
        self.assertTrue(hp.combo_items[int(act1_h.data())].isChecked())
        self.assertTrue(vp.combo_items[int(act1_h.data())].isChecked())
        self.assertFalse(hp.combo_items[int(act2_h.data())].isChecked())

        # 从组合（1）切换到组合（2）：自动退出组合（1），仅勾选组合（2）全部点
        act2_v.trigger()
        combo2_pts = {"JC2", "JC11", "JC22", "JC24"}
        self.assertEqual(cp.active_combo_id, int(act2_h.data()))
        self.assertEqual(hp._checked, combo2_pts)
        self.assertEqual(vp._checked, combo2_pts)
        self.assertEqual([s.point for s in hp.data.series], ["JC2", "JC11", "JC22", "JC24"])
        self.assertEqual([s.point for s in vp.data.series], ["JC2", "JC11", "JC22", "JC24"])
        self.assertFalse(hp.combo_items[int(act1_h.data())].isChecked())
        self.assertFalse(vp.combo_items[int(act1_h.data())].isChecked())
        self.assertTrue(hp.combo_items[int(act2_h.data())].isChecked())
        self.assertTrue(vp.combo_items[int(act2_h.data())].isChecked())

        # 手动再勾选其他点后退出当前组合高亮/状态
        hp._boxes["JC1"].setChecked(True)
        self.assertIsNone(cp.active_combo_id)
        self.assertIn("JC1", hp._checked)
        self.assertTrue(hp.combo_items[int(act2_h.data())].isChecked() is False)

        # 关闭后重新打开同一工程：组合随工程保留、顺序与备注一致、两边仍互通
        win.close()
        win2 = mw.MainWindow(self.db_path, self.ctl)
        win2.show()
        for _ in range(10):
            self.app.processEvents()
        self.win = win2
        cp2 = win2.chart_page
        hp2, vp2 = cp2.h_panel, cp2.v_panel
        self.assertEqual([a.text() for a in hp2.combo_menu.actions()], expected2)
        self.assertEqual([a.text() for a in vp2.combo_menu.actions()], expected2)
        self.assertEqual(hp2.combo_items[int(hp2.combo_menu.actions()[1].data())].toolTip(), "组合一备注")
        # 重开后选中组合（2）仍可正常应用
        hp2.combo_menu.actions()[2].trigger()
        self.assertEqual(hp2._checked, combo2_pts)
        self.assertEqual(vp2._checked, combo2_pts)

        # 通过“管理组合”管理已有组合：重命名+重备注+重新组合当前激活组合，曲线实时更新
        def manage_edit_exec(dlg):
            dlg.combo_list.setCurrentRow(1)  # 组合（2）
            dlg.edit_form.name_edit.setText("组合（2）改")
            dlg.edit_form.note_edit.setText("修改后备注")
            dlg.edit_form.boxes["JC22"].setChecked(False)
            dlg.edit_form.boxes["JC21"].setChecked(True)
            dlg.save_edit()
            return dlg.result()

        orig_mgr = PointComboManagerDialog.exec_
        PointComboManagerDialog.exec_ = manage_edit_exec
        try:
            hp2.combo_menu.actions()[0].trigger()  # 点击“管理组合”
        finally:
            PointComboManagerDialog.exec_ = orig_mgr
        expected3 = ["管理组合", "组合（1）", "组合（2）改"]
        self.assertEqual([a.text() for a in hp2.combo_menu.actions()], expected3)
        self.assertEqual([a.text() for a in vp2.combo_menu.actions()], expected3)
        self.assertEqual(
            hp2.combo_items[int(hp2.combo_menu.actions()[2].data())].toolTip(), "修改后备注")
        new2_pts = {"JC2", "JC11", "JC21", "JC24"}
        self.assertEqual(cp2.active_combo_id, int(hp2.combo_menu.actions()[2].data()))
        self.assertEqual(hp2._checked, new2_pts)
        self.assertEqual(vp2._checked, new2_pts)
        self.assertEqual([s.point for s in hp2.data.series], ["JC2", "JC11", "JC21", "JC24"])
        self.assertEqual([s.point for s in vp2.data.series], ["JC2", "JC11", "JC21", "JC24"])

        # 删除非激活组合（1）：其余菜单与当前曲线保持不变
        def manage_delete_exec(dlg):
            dlg.combo_list.setCurrentRow(0)  # 组合（1）
            dlg.delete_selected()
            return dlg.result()

        PointComboManagerDialog.exec_ = manage_delete_exec
        try:
            hp2.combo_menu.actions()[0].trigger()
        finally:
            PointComboManagerDialog.exec_ = orig_mgr
        expected4 = ["管理组合", "组合（2）改"]
        self.assertEqual([a.text() for a in hp2.combo_menu.actions()], expected4)
        self.assertEqual([a.text() for a in vp2.combo_menu.actions()], expected4)
        self.assertEqual(cp2.active_combo_id, int(hp2.combo_menu.actions()[1].data()))
        self.assertEqual(hp2._checked, new2_pts)
        self.assertEqual(vp2._checked, new2_pts)

        # 删除当前激活组合（2）改：菜单仅剩“管理组合”，组合状态退出
        def manage_delete_active_exec(dlg):
            dlg.combo_list.setCurrentRow(0)
            dlg.delete_selected()
            return dlg.result()

        PointComboManagerDialog.exec_ = manage_delete_active_exec
        try:
            hp2.combo_menu.actions()[0].trigger()
        finally:
            PointComboManagerDialog.exec_ = orig_mgr
        self.assertEqual([a.text() for a in hp2.combo_menu.actions()], ["管理组合"])
        self.assertEqual([a.text() for a in vp2.combo_menu.actions()], ["管理组合"])
        self.assertIsNone(cp2.active_combo_id)
        self.assertEqual(win2.db.list_point_combos(), [])


if __name__ == "__main__":
    unittest.main()

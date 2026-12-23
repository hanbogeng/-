# -*- coding: utf-8 -*-
import math
import os
import shutil
import tempfile
import unittest

from core.calculator import (
    CalcEngine,
    excel_round,
    fmt_excel_number,
    parse_main_slide_angle,
    project_on_direction,
)
import core.calculator as calculator_module
from core.db import ProjectDB, ProjectError
from tests.support import base_dataset, make_project

C235 = math.cos(math.radians(235.0))
C145 = math.cos(math.radians(145.0))


class RoundTests(unittest.TestCase):
    def test_excel_round_half_up(self):
        self.assertEqual(excel_round(2.25, 1), 2.3)
        self.assertEqual(excel_round(2.24, 1), 2.2)
        self.assertEqual(excel_round(2.345, 2), 2.35)
        self.assertEqual(excel_round(0.0, 2), 0.0)

    def test_fmt_excel_number(self):
        self.assertEqual(fmt_excel_number(2.0, 1), "2")
        self.assertEqual(fmt_excel_number(2.25, 1), "2.3")
        self.assertEqual(fmt_excel_number(2.67, 2), "2.67")
        self.assertEqual(fmt_excel_number(2.60, 2), "2.6")


class CalculatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jccalc_")
        self.h, self.v, self.dates = base_dataset()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _engine(self, policy="carry"):
        db = make_project(self.tmp, self.h, self.v, self.dates, policy=policy, name=f"测试_{policy}")
        self.addCleanup(db.close)
        return db, CalcEngine(db)

    # ------------------------------------------------------------------ H
    def test_horizontal_round1_initial(self):
        _, e = self._engine()
        b = e.h_block(1)
        self.assertEqual(b.analysis_text, "本次为初始值采集")
        self.assertEqual(b.valid_count, 0)
        self.assertEqual([r.point for r in b.results], ["JC1", "JC2"])
        for r in b.results:
            self.assertEqual(r.status, "initial")
            self.assertEqual((r.inc_x, r.inc_y, r.cum_x, r.cum_y, r.proj, r.rate),
                             (0.0, 0.0, 0.0, 0.0, 0.0, 0.0))
        self.assertIn("主滑方向位移量为正表示向主滑方向滑动，为负表示向相反方向滑动。", b.note_text)

    def test_horizontal_formulas_and_rates(self):
        _, e = self._engine()
        b = e.h_block(2)
        r1 = next(r for r in b.results if r.point == "JC1")
        self.assertEqual(r1.status, "ok")
        self.assertAlmostEqual(r1.inc_x, 1000 * (100.002 - 100.000))
        self.assertAlmostEqual(r1.inc_y, 1000 * (200.001 - 200.000))
        self.assertAlmostEqual(r1.cum_x, 2.0)
        self.assertAlmostEqual(r1.cum_y, 1.0)
        self.assertAlmostEqual(r1.proj, 2.0 * C235 + 1.0 * C145)
        # 第2次日期 2025-01-03 与第1次 2025-01-01 相差 2 天；速率用未修约位移 ÷ 天数
        self.assertAlmostEqual(r1.rate, abs(r1.proj) / 2.0)

        # 第3次：天数 5；JC1 本次/上次/累计
        b3 = e.h_block(3)
        r3 = next(r for r in b3.results if r.point == "JC1")
        self.assertAlmostEqual(r3.inc_x, 2.0)
        self.assertAlmostEqual(r3.cum_x, 4.0)
        self.assertAlmostEqual(r3.cum_y, 2.0)
        self.assertAlmostEqual(r3.proj, 4.0 * C235 + 2.0 * C145)
        self.assertAlmostEqual(r3.rate, abs(r3.proj) / 5.0)
        self.assertAlmostEqual(r3.prev_x, 100.002)
        self.assertAlmostEqual(r3.init_x, 100.0)

    def test_carry_policy_missing(self):
        _, e = self._engine("carry")
        b = e.h_block(2)
        r2 = next(r for r in b.results if r.point == "JC2")
        self.assertEqual(r2.status, "carried")
        self.assertEqual((r2.cur_x, r2.cur_y), (100.0, 200.0))  # 延续上次
        self.assertEqual((r2.inc_x, r2.inc_y, r2.cum_x, r2.cum_y, r2.proj), (0.0, 0.0, 0.0, 0.0, 0.0))
        self.assertEqual(r2.rate, 0.0)
        self.assertIn("JC2第2次观测缺失（延续上次）", b.note_text)
        self.assertEqual(e.missing_cells("H"), [("JC2", 2)])

        # 第3次 JC2 恢复观测：以恢复首期观测值作为新初始值，累计位移延续缺失前数值（0）
        b3 = e.h_block(3)
        r2_3 = next(r for r in b3.results if r.point == "JC2")
        self.assertEqual(r2_3.status, "resumed")
        self.assertAlmostEqual(r2_3.init_x, 100.010)
        self.assertAlmostEqual(r2_3.init_y, 200.010)
        self.assertAlmostEqual(r2_3.cur_x, 100.010)
        self.assertIsNone(r2_3.prev_x)
        self.assertIsNone(r2_3.inc_x)
        self.assertAlmostEqual(r2_3.cum_x, 0.0)
        self.assertAlmostEqual(r2_3.cum_y, 0.0)
        self.assertAlmostEqual(r2_3.rate, 0.0)
        self.assertIn("JC2第3次观测恢复，初始值已更换，累计位移量延续恢复前的数值", b3.note_text)

        # 第4次：以第3次为新初始值，本次位移/累计位移按新基线计算并叠加此前累计量
        b4 = e.h_block(4)
        r2_4 = next(r for r in b4.results if r.point == "JC2")
        self.assertEqual(r2_4.status, "ok")
        self.assertAlmostEqual(r2_4.init_x, 100.010)
        self.assertAlmostEqual(r2_4.prev_x, 100.010)
        self.assertAlmostEqual(r2_4.inc_x, 2.0)
        self.assertAlmostEqual(r2_4.inc_y, 10.0)
        self.assertAlmostEqual(r2_4.cum_x, 2.0)
        self.assertAlmostEqual(r2_4.cum_y, 10.0)
        self.assertAlmostEqual(r2_4.rate, abs(2.0 * C235 + 10.0 * C145) / 9.0)

        # 竖向 JC2 第4次恢复观测同样适用续测规则（第3次竖向缺失）
        vb2 = e.v_block(2)
        v2_2 = next(r for r in vb2.results if r.point == "JC2")
        self.assertEqual(v2_2.status, "ok")
        vb3 = e.v_block(3)
        v2_3 = next(r for r in vb3.results if r.point == "JC2")
        self.assertEqual(v2_3.status, "carried")
        self.assertAlmostEqual(v2_3.cum_h, -10.0)
        vb4 = e.v_block(4)
        v2_4 = next(r for r in vb4.results if r.point == "JC2")
        self.assertEqual(v2_4.status, "resumed")
        self.assertAlmostEqual(v2_4.init_h, 39.980)
        self.assertIsNone(v2_4.prev_h)
        self.assertIsNone(v2_4.inc_h)
        self.assertAlmostEqual(v2_4.cum_h, -10.0)
        self.assertAlmostEqual(v2_4.rate, 10.0 / 9.0)
        self.assertIn("JC2第4次观测恢复，初始值已更换，累计位移量延续恢复前的数值", vb4.note_text)

    def test_blank_policy_missing(self):
        _, e = self._engine("blank")
        b = e.h_block(2)
        r2 = next(r for r in b.results if r.point == "JC2")
        self.assertEqual(r2.status, "missing")
        self.assertIsNone(r2.cur_x)
        self.assertIsNone(r2.proj)
        self.assertIsNone(r2.rate)
        self.assertIn("JC2第2次观测缺失（留空）", b.note_text)

        # 第3次恢复观测：留空策略同样以恢复后的首个观测值为新初始值，累计保留中断前数值
        b3 = e.h_block(3)
        r2_3 = next(r for r in b3.results if r.point == "JC2")
        self.assertEqual(r2_3.status, "resumed")
        self.assertAlmostEqual(r2_3.init_x, 100.010)
        self.assertAlmostEqual(r2_3.init_y, 200.010)
        self.assertEqual((r2_3.cur_x, r2_3.cur_y), (100.010, 200.010))
        self.assertIsNone(r2_3.prev_x)
        self.assertIsNone(r2_3.inc_x)
        self.assertAlmostEqual(r2_3.cum_x, 0.0)  # 中断前（第1次）累计为 0
        self.assertAlmostEqual(r2_3.cum_y, 0.0)
        self.assertAlmostEqual(r2_3.proj, 0.0)
        self.assertAlmostEqual(r2_3.rate, 0.0)
        self.assertIn("JC2第3次观测恢复，初始值已更换，累计位移量延续恢复前的数值", b3.note_text)

        # 第4次：按新初始值计算本次位移与增量，累计叠加中断前数值
        b4 = e.h_block(4)
        r2_4 = next(r for r in b4.results if r.point == "JC2")
        self.assertEqual(r2_4.status, "ok")
        self.assertAlmostEqual(r2_4.init_x, 100.010)
        self.assertAlmostEqual(r2_4.prev_x, 100.010)
        self.assertAlmostEqual(r2_4.inc_x, 2.0)
        self.assertAlmostEqual(r2_4.inc_y, 10.0)
        self.assertAlmostEqual(r2_4.cum_x, 2.0)
        self.assertAlmostEqual(r2_4.cum_y, 10.0)
        self.assertAlmostEqual(r2_4.rate, abs(2.0 * C235 + 10.0 * C145) / 9.0)

        # 竖向 JC2 第3次留空、第4次恢复，同样适用
        vb3 = e.v_block(3)
        v2_3 = next(r for r in vb3.results if r.point == "JC2")
        self.assertEqual(v2_3.status, "missing")
        vb4 = e.v_block(4)
        v2_4 = next(r for r in vb4.results if r.point == "JC2")
        self.assertEqual(v2_4.status, "resumed")
        self.assertAlmostEqual(v2_4.init_h, 39.980)
        self.assertIsNone(v2_4.prev_h)
        self.assertIsNone(v2_4.inc_h)
        self.assertAlmostEqual(v2_4.cum_h, -10.0)  # 中断前（第2次）累计 -10.0 保留
        self.assertAlmostEqual(v2_4.rate, 10.0 / 9.0)

    def test_blank_policy_interruption_keeps_previous_cumulative(self):
        """回归：留空策略下中断前已有非零累计时，恢复首期保留该累计并更换初始值。"""
        dates = {1: "2025-01-01", 2: "2025-01-03", 3: "2025-01-06", 4: "2025-01-10"}
        h = {
            "JC1": {1: (300.000, 400.000), 2: (300.001, 400.000),
                    3: (300.002, 400.000), 4: (300.003, 400.000)},
            "JC2": {1: (100.000, 200.000), 2: (100.005, 200.002), 4: (100.010, 200.020)},
        }
        v = {
            "JC1": {1: 60.000, 2: 59.999, 3: 59.998, 4: 59.997},
            "JC2": {1: 50.0, 2: 49.990, 4: 49.980},
        }
        db = make_project(self.tmp, h, v, dates, policy="blank", name="留空中断")
        self.addCleanup(db.close)
        e = CalcEngine(db)
        # 中断前第 2 次累计：X=5.0, Y=2.0；第 3 次留空
        b3 = e.h_block(3)
        r3 = next(r for r in b3.results if r.point == "JC2")
        self.assertEqual(r3.status, "missing")
        self.assertIn("JC2第3次观测缺失（留空）", b3.note_text)
        # 第 4 次恢复：初始值改为第 4 次观测值，累计保留第 2 次的 5.0 / 2.0
        b4 = e.h_block(4)
        r4 = next(r for r in b4.results if r.point == "JC2")
        self.assertEqual(r4.status, "resumed")
        self.assertAlmostEqual(r4.init_x, 100.010)
        self.assertAlmostEqual(r4.init_y, 200.020)
        self.assertAlmostEqual(r4.cum_x, 5.0)
        self.assertAlmostEqual(r4.cum_y, 2.0)
        self.assertIsNone(r4.prev_x)
        self.assertIsNone(r4.inc_x)
        proj = 5.0 * C235 + 2.0 * C145
        self.assertAlmostEqual(r4.proj, proj, places=6)
        self.assertAlmostEqual(r4.rate, abs(proj) / 9.0, places=6)
        vb4 = e.v_block(4)
        v4 = next(r for r in vb4.results if r.point == "JC2")
        self.assertEqual(v4.status, "resumed")
        self.assertAlmostEqual(v4.init_h, 49.980)
        self.assertAlmostEqual(v4.cum_h, -10.0)
        self.assertAlmostEqual(v4.rate, 10.0 / 9.0)

    def test_new_point_starts_at_first_monitoring(self):
        for policy in ("carry", "blank"):
            _, e = self._engine(policy)
            b2 = e.h_block(2)
            self.assertNotIn("JC3", [r.point for r in b2.results])
            b3 = e.h_block(3)
            r = next(r for r in b3.results if r.point == "JC3")
            self.assertEqual(r.status, "new")
            self.assertEqual(r.first_obs, 3)
            self.assertAlmostEqual(r.init_x, 100.100)
            self.assertAlmostEqual(r.init_y, 200.100)
            self.assertEqual((r.proj, r.rate, r.cum_x, r.cum_y), (0.0, 0.0, 0.0, 0.0))
            self.assertNotIn("JC3第3次观测缺失", b3.note_text)
            # 第4次起算
            b4 = e.h_block(4)
            r4 = next(x for x in b4.results if x.point == "JC3")
            self.assertEqual(r4.status, "ok")
            self.assertAlmostEqual(r4.init_x, 100.100)
            self.assertAlmostEqual(r4.inc_x, 3.0)
            self.assertAlmostEqual(r4.inc_y, 1.0)
            self.assertAlmostEqual(r4.cum_x, 3.0)
            self.assertAlmostEqual(r4.cum_y, 1.0)
            self.assertAlmostEqual(r4.proj, 3.0 * C235 + 1.0 * C145)
            # 速率天数以该点首次观测日期起算：2025-01-06 → 2025-01-10 共 4 天
            self.assertAlmostEqual(r4.rate, abs(r4.proj) / 4.0)

    def test_statistics_and_analysis_text(self):
        _, e = self._engine()
        b = e.h_block(4)
        vals = [(r.point, r.proj) for r in b.results
                if r.status in ("ok", "carried", "resumed") and r.proj is not None]
        best_pt, best_v = max(vals, key=lambda kv: abs(kv[1]))
        rates = [(r.point, r.rate) for r in b.results
                 if r.status in ("ok", "carried", "resumed") and r.rate is not None]
        best_r_pt, best_r = max(rates, key=lambda kv: abs(kv[1]))
        # max() 在并列时返回先出现者，与点序一致
        self.assertEqual(b.max_disp_point, best_pt)
        self.assertEqual(b.max_disp, excel_round(abs(best_v), 1))
        self.assertEqual(b.max_rate_point, best_r_pt)
        self.assertEqual(b.max_rate, excel_round(abs(best_r), 2))
        self.assertTrue(b.analysis_text.startswith(
            "数据统计：截至本次监测，水平位移监测点在主滑方向累计最大位移量为"))
        self.assertIn(f"该点为{best_pt}；平均变化速率最大为", b.analysis_text)
        self.assertTrue(b.analysis_text.endswith("mm/d。"))

    def test_marks_added_to_note(self):
        db, e = self._engine()
        db.set_mark("H", 2, "JC1", "疑似扰动")
        db.set_mark("H", 2, "JC2", "")
        e2 = CalcEngine(db)
        b = e2.h_block(2)
        self.assertIn("异常标记：JC1（疑似扰动）", b.note_text)
        self.assertIn("异常标记：JC2", b.note_text)
        self.assertEqual(e2.stats()["marks"], 2)
        db.remove_mark("H", 2, "JC2")
        self.assertEqual(CalcEngine(db).stats()["marks"], 1)

    # ------------------------------------------------------------------ V
    def test_vertical_formulas(self):
        _, e = self._engine("carry")
        b1 = e.v_block(1)
        self.assertEqual(b1.analysis_text, "本次为初始值采集")
        self.assertEqual(b1.note_text, "规定沉降为负，反之为正。")

        b2 = e.v_block(2)
        r = next(x for x in b2.results if x.point == "JC1")
        self.assertAlmostEqual(r.inc_h, 1000 * (49.998 - 50.000))
        self.assertAlmostEqual(r.cum_h, -2.0)
        self.assertAlmostEqual(r.rate, 2.0 / 2.0)
        self.assertTrue(b2.analysis_text.startswith("数据统计：截至本次监测，竖向位移累计最大位移量为"))
        self.assertIn("该点为", b2.analysis_text)

        # 竖向 JC2 第3次缺失（carry）
        r2 = next(x for x in b2.results if x.point == "JC2")
        self.assertEqual(r2.status, "ok")
        self.assertAlmostEqual(r2.inc_h, -10.0)
        b3 = e.v_block(3)
        r2_3 = next(x for x in b3.results if x.point == "JC2")
        self.assertEqual(r2_3.status, "carried")
        self.assertEqual(r2_3.cur_h, 39.99)
        self.assertEqual(r2_3.inc_h, 0.0)
        self.assertAlmostEqual(r2_3.cum_h, -10.0)
        self.assertAlmostEqual(r2_3.rate, abs(-10.0) / 5.0)
        self.assertIn("JC2第3次观测缺失（延续上次）", b3.note_text)
        # 竖向新增点 JC3 第3次初始
        r3 = next(x for x in b3.results if x.point == "JC3")
        self.assertEqual(r3.status, "new")
        self.assertEqual(r3.init_h, 30.0)

    def test_rate_uses_unrounded_displacement(self):
        """回归：平均变化速率 = |未修约位移| ÷ 天数（与 Excel =ABS(L/$N$) 一致）。"""
        tmp = tempfile.mkdtemp(prefix="jcrate_")
        self.addCleanup(shutil.rmtree, tmp, True)
        db = ProjectDB.create(os.path.join(tmp, "rate.db"), "速率")
        db.set_meta({"main_slide_angle": "235"})
        db.add_manual_round(1, "2026-12-22", [
            {"point": "JC1", "x": 3518305.5526, "y": 408280.4593, "h": 1244.0816},
            {"point": "JC2", "x": 3518323.7413, "y": 408263.5316, "h": 1244.1859},
        ])
        db.add_manual_round(2, "2026-12-23", [
            {"point": "JC1", "x": 3518305.5522, "y": 408280.4591, "h": 1244.0814},
            {"point": "JC2", "x": 3518323.7406, "y": 408263.5299, "h": 1244.1858},
            {"point": "JC3", "x": 3518343.9383, "y": 408244.1051, "h": 1243.8556},
        ])
        e = CalcEngine(db)
        b = e.h_block(2)
        r1 = next(r for r in b.results if r.point == "JC1")
        r2 = next(r for r in b.results if r.point == "JC2")
        # 主滑方向位移显示为 0.4 / 1.8（未修约 0.39326 / 1.79406），速率按未修约值 ÷ 1 天
        self.assertAlmostEqual(r1.proj, 0.393261, places=5)
        self.assertAlmostEqual(r1.rate, abs(r1.proj) / 1.0, places=6)
        self.assertAlmostEqual(r2.rate, abs(r2.proj) / 1.0, places=6)
        self.assertAlmostEqual(b.max_rate, 1.79)   # ROUND(1.79406, 2)
        self.assertEqual(b.max_rate_point, "JC2")
        self.assertIn("平均变化速率最大为1.79mm/d", b.analysis_text)
        vb = e.v_block(2)
        v1 = next(r for r in vb.results if r.point == "JC1")
        v2 = next(r for r in vb.results if r.point == "JC2")
        self.assertAlmostEqual(v1.rate, 0.2)   # |−0.2| / 1 天
        self.assertAlmostEqual(v2.rate, 0.1)   # |−0.1| / 1 天
        # 多天：本次日期与首次观测日期相差 2 天
        db.set_round_date(2, "2026-12-24")
        e2 = CalcEngine(db)
        self.assertAlmostEqual(e2.h_block(2).results[0].rate, abs(r1.proj) / 2.0)
        self.assertAlmostEqual(e2.h_block(2).results[1].rate, abs(r2.proj) / 2.0)
        db.close()

    def test_new_point_rate_days_from_point_first_obs(self):
        """回归（JC24 情形）：新增点速率天数自该点首次观测日期起算，而非工程第1次。"""
        dates = {31: "2025-01-01", 32: "2025-02-24"}  # 该点首次 31 → 本次 32 共 54 天
        h = {"JC24": {31: (100.0000, 200.0000), 32: (100.0100, 199.9974)}}
        db = make_project(self.tmp, h, {}, dates, policy="carry", name="新增点天数")
        self.addCleanup(db.close)
        e = CalcEngine(db)
        b31 = e.h_block(31)
        r31 = next(r for r in b31.results if r.point == "JC24")
        self.assertEqual(r31.status, "new")
        self.assertEqual(r31.rate, 0.0)
        b32 = e.h_block(32)
        r32 = next(r for r in b32.results if r.point == "JC24")
        self.assertEqual(r32.status, "ok")
        proj = 10.0 * C235 + (-2.6) * C145
        self.assertAlmostEqual(r32.proj, proj, places=6)
        self.assertAlmostEqual(r32.rate, abs(proj) / 54.0, places=6)
        self.assertAlmostEqual(r32.rate, 0.0667772, places=6)

    def test_missing_date_gives_none_rate(self):
        h, v, dates = base_dataset()
        dates = {k: d for k, d in dates.items() if k != 2}
        db = make_project(self.tmp, h, v, dates, policy="carry", name="缺日期")
        self.addCleanup(db.close)
        e = CalcEngine(db)
        b = e.h_block(2)
        r = next(x for x in b.results if x.point == "JC1")
        self.assertEqual(r.status, "ok")
        self.assertIsNone(r.rate)
        self.assertEqual(b.max_rate, None)
        self.assertIn("平均变化速率无法计算", b.analysis_text)

    def test_stats(self):
        _, e = self._engine()
        st = e.stats()
        self.assertEqual(st["points"], 3)
        self.assertEqual(st["h_rounds"], 4)
        self.assertEqual(st["v_rounds"], 4)
        self.assertEqual(st["h_missing"], 1)
        self.assertEqual(st["v_missing"], 1)
        self.assertEqual(st["marks"], 0)

    def test_project_create_open_validation(self):
        path = self.tmp + "/validate.db"
        with self.assertRaises(ProjectError):
            ProjectDB.open(path)
        db = ProjectDB.create(path, "校验工程")
        db.close()
        db = ProjectDB.open(path)
        self.assertEqual(db.get_meta()["name"], "校验工程")
        db.close()
        bad = self.tmp + "/bad.db"
        with open(bad, "w", encoding="utf-8") as f:
            f.write("not a db")
        with self.assertRaises(ProjectError):
            ProjectDB.open(bad)
        # 打开其他 SQLite 数据库时不得改动其结构
        import sqlite3
        other = self.tmp + "/other.db"
        c = sqlite3.connect(other)
        c.execute("CREATE TABLE t (a INTEGER)")
        c.commit()
        c.close()
        with self.assertRaises(ProjectError):
            ProjectDB.open(other)
        c = sqlite3.connect(other)
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        c.close()
        self.assertEqual(tables, {"t"})

    def test_manual_round_and_edit_persistence(self):
        db, _ = self._engine("carry")
        db.add_manual_round(5, "2025-01-12", [
            {"point": "JC1", "x": 100.008, "y": 200.004, "h": 49.994},
            {"point": "JC4", "x": 101.0, "y": 201.0, "h": 31.0},
            {"point": "JC2", "x": None, "y": None, "h": None},
        ])
        e = CalcEngine(db)
        self.assertEqual(e.h_max_obs, 5)
        b5 = e.h_block(5)
        r1 = next(x for x in b5.results if x.point == "JC1")
        self.assertAlmostEqual(r1.inc_x, 2.0)
        self.assertAlmostEqual(r1.cum_x, 8.0)
        # 第5次日期 2025-01-12 与第1次 2025-01-01 相差 11 天；速率用未修约位移
        self.assertAlmostEqual(r1.rate, abs(8.0 * C235 + 4.0 * C145) / 11.0)
        r4 = next(x for x in b5.results if x.point == "JC4")
        self.assertEqual(r4.status, "new")
        r2 = next(x for x in b5.results if x.point == "JC2")
        self.assertEqual(r2.status, "carried")

        # 修改往期数据（X 成对更新）后重新计算
        db.set_h_component("JC1", 2, "x", 100.012)
        e2 = CalcEngine(db)
        r = next(x for x in e2.h_block(2).results if x.point == "JC1")
        self.assertAlmostEqual(r.inc_x, 12.0)
        self.assertAlmostEqual(r.cum_x, 12.0)
        # 删除某分量：X 有值 Y 被清空 → 该期坐标不完整，视为缺失并按策略处理
        db.set_h_component("JC1", 3, "y", None)
        e3 = CalcEngine(db)
        self.assertNotIn(3, e3.h_data["JC1"])
        r3 = next(x for x in e3.h_block(3).results if x.point == "JC1")
        self.assertEqual(r3.status, "carried")
        self.assertEqual((r3.cur_x, r3.cur_y), (100.012, 200.001))  # 延续第2次的有效值
        # 若整期所有点都无有效坐标，则该期不再出现在观测期次中
        db.set_h_component("JC1", 2, "y", None)
        e4 = CalcEngine(db)
        self.assertNotIn(2, e4.h_rounds)
        self.assertIsNone(e4.h_block(2))

    # ------------------------------------------------------ 主滑方向设置
    def test_no_default_main_slide_angle_disables_projection(self):
        """主滑方向无默认值：未填写时不计算换算位移量和平均变化速率。"""
        self.assertFalse(hasattr(calculator_module, "COS_235"))
        self.assertFalse(hasattr(calculator_module, "COS_145"))
        db = make_project(self.tmp, self.h, self.v, self.dates, policy="carry",
                          name="未设主滑方向", main_slide_angle="")
        self.addCleanup(db.close)
        blank = ProjectDB.create(os.path.join(self.tmp, "newblank.db"), "空")
        self.assertEqual(blank.get_meta()["main_slide_angle"], "")
        blank.close()
        self.assertEqual(db.get_meta()["main_slide_angle"], "")
        e = CalcEngine(db)
        self.assertIsNone(e.main_slide_angle)
        b1 = e.h_block(1)
        r1 = next(r for r in b1.results if r.point == "JC1")
        self.assertIsNone(r1.proj)
        self.assertIsNone(r1.rate)
        b2 = e.h_block(2)
        r2 = next(r for r in b2.results if r.point == "JC1")
        # X/Y 累计位移仍计算，但不投影、不算速率
        self.assertAlmostEqual(r2.cum_x, 2.0)
        self.assertAlmostEqual(r2.cum_y, 1.0)
        self.assertIsNone(r2.proj)
        self.assertIsNone(r2.rate)
        self.assertEqual(b2.valid_count, 0)
        self.assertIsNone(b2.max_disp)
        self.assertIsNone(b2.max_rate)
        self.assertIn("未设置主滑方向", b2.analysis_text)
        self.assertIn("未设置主滑方向", b2.note_text)
        self.assertNotIn("主滑方向位移量为正", b2.note_text)
        # 竖向位移及速率不受影响
        vb2 = e.v_block(2)
        v1 = next(r for r in vb2.results if r.point == "JC1")
        self.assertAlmostEqual(v1.cum_h, -2.0)
        self.assertAlmostEqual(v1.rate, 1.0)

    def test_custom_main_slide_angle_formula(self):
        """投影公式 S = ΔX·cos(α) + ΔY·sin(α)，由工程设置决定且可随时更换。"""
        db = make_project(self.tmp, self.h, self.v, self.dates, policy="carry",
                          name="自定义角度", main_slide_angle="90")
        self.addCleanup(db.close)
        e = CalcEngine(db)
        self.assertEqual(e.main_slide_angle, 90.0)
        r = next(r for r in e.h_block(2).results if r.point == "JC1")
        self.assertAlmostEqual(r.cum_x, 2.0)
        self.assertAlmostEqual(r.cum_y, 1.0)
        self.assertAlmostEqual(r.proj, 1.0)
        self.assertAlmostEqual(r.rate, 0.5)
        # 改为 0° → 投影只取 ΔX
        db.set_meta({"main_slide_angle": "0"})
        e2 = CalcEngine(db)
        r2 = next(r for r in e2.h_block(2).results if r.point == "JC1")
        self.assertAlmostEqual(r2.proj, 2.0)
        self.assertAlmostEqual(r2.rate, 1.0)
        # 文本中不再硬编码 235/145
        self.assertAlmostEqual(project_on_direction(2.0, 1.0, 45.0), 3.0 / math.sqrt(2.0))
        self.assertNotIn("235", e2.h_block(2).note_text)
        # 清空设置后恢复为不计算
        db.set_meta({"main_slide_angle": ""})
        e3 = CalcEngine(db)
        self.assertIsNone(e3.main_slide_angle)
        self.assertIsNone(next(r for r in e3.h_block(2).results if r.point == "JC1").proj)

    def test_parse_main_slide_angle(self):
        self.assertIsNone(parse_main_slide_angle(None))
        self.assertIsNone(parse_main_slide_angle(""))
        self.assertIsNone(parse_main_slide_angle("   "))
        self.assertIsNone(parse_main_slide_angle("abc"))
        self.assertIsNone(parse_main_slide_angle("nan"))
        self.assertIsNone(parse_main_slide_angle("inf"))
        self.assertEqual(parse_main_slide_angle("235"), 235.0)
        self.assertEqual(parse_main_slide_angle("235°"), 235.0)
        self.assertEqual(parse_main_slide_angle(" 235.5 度 "), 235.5)


class LeaderMigrationTests(unittest.TestCase):
    """v1 工程默认把监测负责人写成“黄涛”，打开时迁移清空；自定义负责人保留。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jcmig_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_new_project_leader_empty(self):
        db = ProjectDB.create(os.path.join(self.tmp, "new.db"), "新工程")
        self.assertEqual(db.get_meta()["leader"], "")
        self.assertEqual(db.get_meta()["schema_version"], "2")
        db.close()

    def test_migrate_clears_old_default_leader(self):
        path = os.path.join(self.tmp, "old.db")
        db = ProjectDB.create(path, "旧工程")
        db.set_meta({"leader": "黄涛", "schema_version": "1"})
        db.close()
        db = ProjectDB.open(path)
        try:
            self.assertEqual(db.get_meta()["leader"], "")
            self.assertEqual(db.get_meta()["schema_version"], "2")
        finally:
            db.close()
        # 再次打开保持为空
        db = ProjectDB.open(path)
        try:
            self.assertEqual(db.get_meta()["leader"], "")
        finally:
            db.close()

    def test_migrate_keeps_custom_leader(self):
        path = os.path.join(self.tmp, "custom.db")
        db = ProjectDB.create(path, "自定义工程")
        db.set_meta({"leader": "李四", "schema_version": "1"})
        db.close()
        db = ProjectDB.open(path)
        try:
            self.assertEqual(db.get_meta()["leader"], "李四")
            self.assertEqual(db.get_meta()["schema_version"], "2")
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()

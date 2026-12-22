# -*- coding: utf-8 -*-
import math
import os
import shutil
import tempfile
import unittest

from core.calculator import CalcEngine, excel_round, fmt_excel_number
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
        # 第2次日期 2025-01-03 与第1次 2025-01-01 相差 2 天
        self.assertAlmostEqual(r1.rate, excel_round(abs(r1.proj), 1) / 2.0)  # 位移修约至 0.1mm 后再除以天数

        # 第3次：天数 5；JC1 本次/上次/累计
        b3 = e.h_block(3)
        r3 = next(r for r in b3.results if r.point == "JC1")
        self.assertAlmostEqual(r3.inc_x, 2.0)
        self.assertAlmostEqual(r3.cum_x, 4.0)
        self.assertAlmostEqual(r3.cum_y, 2.0)
        self.assertAlmostEqual(r3.proj, 4.0 * C235 + 2.0 * C145)
        self.assertAlmostEqual(r3.rate, excel_round(abs(r3.proj), 1) / 5.0)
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

        # 第3次 JC2 正常：上次值取延续后的值（即初始值）
        b3 = e.h_block(3)
        r2_3 = next(r for r in b3.results if r.point == "JC2")
        self.assertEqual(r2_3.status, "ok")
        self.assertAlmostEqual(r2_3.prev_x, 100.0)
        self.assertAlmostEqual(r2_3.cur_x, 100.010)
        self.assertAlmostEqual(r2_3.inc_x, 10.0)
        self.assertAlmostEqual(r2_3.cum_x, 10.0)
        self.assertAlmostEqual(r2_3.cum_y, 10.0)

    def test_blank_policy_missing(self):
        _, e = self._engine("blank")
        b = e.h_block(2)
        r2 = next(r for r in b.results if r.point == "JC2")
        self.assertEqual(r2.status, "missing")
        self.assertIsNone(r2.cur_x)
        self.assertIsNone(r2.proj)
        self.assertIsNone(r2.rate)
        self.assertIn("JC2第2次观测缺失（留空）", b.note_text)

        # 下一有效期的上次值取缺失前最近有效值（第1次）
        b3 = e.h_block(3)
        r2_3 = next(r for r in b3.results if r.point == "JC2")
        self.assertEqual(r2_3.status, "ok")
        self.assertAlmostEqual(r2_3.prev_x, 100.0)
        self.assertAlmostEqual(r2_3.cur_x, 100.010)
        self.assertAlmostEqual(r2_3.inc_x, 10.0)
        self.assertAlmostEqual(r2_3.cum_x, 10.0)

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
            self.assertAlmostEqual(r4.rate, excel_round(abs(r4.proj), 1) / 9.0)  # 01-01 到 01-10 共 9 天

    def test_statistics_and_analysis_text(self):
        _, e = self._engine()
        b = e.h_block(4)
        vals = [(r.point, r.proj) for r in b.results if r.status in ("ok", "carried") and r.proj is not None]
        best_pt, best_v = max(vals, key=lambda kv: abs(kv[1]))
        rates = [(r.point, r.rate) for r in b.results if r.status in ("ok", "carried") and r.rate is not None]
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

    def test_rate_uses_displayed_displacement(self):
        """回归：日均速率按报表显示的位移量（0.1mm 修约值）÷ 天数，避免比显示值小 0.01。"""
        tmp = tempfile.mkdtemp(prefix="jcrate_")
        self.addCleanup(shutil.rmtree, tmp, True)
        db = ProjectDB.create(os.path.join(tmp, "rate.db"), "速率")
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
        # 主滑方向位移 0.39326 / 1.79406（显示为 0.4 / 1.8），速率应同为 0.40 / 1.80
        self.assertAlmostEqual(r1.proj, 0.393261, places=5)
        self.assertAlmostEqual(r1.rate, 0.4)
        self.assertAlmostEqual(r2.rate, 1.8)
        self.assertEqual(b.max_rate, 1.8)
        self.assertEqual(b.max_rate_point, "JC2")
        self.assertIn("平均变化速率最大为1.8mm/d", b.analysis_text)
        vb = e.v_block(2)
        v1 = next(r for r in vb.results if r.point == "JC1")
        v2 = next(r for r in vb.results if r.point == "JC2")
        self.assertAlmostEqual(v1.rate, 0.2)   # |−0.2| / 1 天
        self.assertAlmostEqual(v2.rate, 0.1)   # |−0.1| / 1 天
        # 多天：仍按 0.1mm 修约后的位移 ÷ 天数
        db.set_round_date(2, "2026-12-24")    # 2 天
        e2 = CalcEngine(db)
        self.assertAlmostEqual(e2.h_block(2).results[0].rate, 0.4 / 2.0)
        self.assertAlmostEqual(e2.h_block(2).results[1].rate, 1.8 / 2.0)
        db.close()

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
        self.assertAlmostEqual(r1.rate, excel_round(abs(8.0 * C235 + 4.0 * C145), 1) / 11.0)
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


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""变化曲线图数据、坐标轴、配色/点样等测试。"""
import datetime as dt
import os
import re
import shutil
import tempfile
import unittest

from core.calculator import CalcEngine, project_on_direction
from core.charting import (
    build_chart_data,
    build_time_ticks,
    compute_y_axis,
    marker_style,
    palette_color,
    tick_text,
)
from tests.support import base_dataset, make_project

MISSING_MSG = "未设置主滑方向"


class ChartingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jcchart_")
        self.h, self.v, self.dates = base_dataset()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _engine(self, policy="carry", angle="235"):
        db = make_project(self.tmp, self.h, self.v, self.dates, policy=policy,
                          name=f"图表_{policy}_{angle}", main_slide_angle=angle)
        self.addCleanup(db.close)
        return db, CalcEngine(db)

    def test_horizontal_chart_uses_projected_displacement(self):
        _, e = self._engine()
        data = build_chart_data(e, "H", ["JC1", "JC2"], "自定义水平图名")
        self.assertEqual(data.title, "自定义水平图名")
        self.assertFalse(data.error)
        self.assertEqual([s.point for s in data.series], ["JC1", "JC2"])
        self.assertEqual(data.start_date, dt.date(2025, 1, 1))
        self.assertEqual(data.end_date, dt.date(2025, 1, 10))
        self.assertEqual(data.total_days, 9)
        jc1 = data.series[0]
        self.assertEqual(jc1.point, "JC1")
        self.assertEqual(len(jc1.points), 4)
        for k, cp in enumerate(jc1.points, start=1):
            res = next(r for r in e.h_block(k).results if r.point == "JC1")
            self.assertEqual(cp.round_no, k)
            self.assertEqual(cp.date, dt.date.fromisoformat(e.dates[k]))
            self.assertAlmostEqual(cp.value, res.proj, places=9)
            self.assertAlmostEqual(cp.rate, res.rate, places=9)
        # 第一个点的初始期位移为 0
        self.assertEqual(jc1.points[0].value, 0.0)
        # 只选中 JC3：横轴从该点首次观测日期开始
        only3 = build_chart_data(e, "H", ["JC3"])
        self.assertEqual([s.point for s in only3.series], ["JC3"])
        self.assertEqual(only3.start_date, dt.date(2025, 1, 6))
        self.assertEqual(only3.end_date, dt.date(2025, 1, 10))
        self.assertEqual(only3.x_ticks[0].label, "2025/01/06")
        self.assertEqual(only3.x_ticks[-1].label, "2025/01/10")

    def test_vertical_chart_uses_cumulative_displacement(self):
        _, e = self._engine()
        data = build_chart_data(e, "V", ["JC1", "JC3"])
        self.assertFalse(data.error)
        self.assertEqual([s.point for s in data.series], ["JC1", "JC3"])
        # 竖向位移曲线图纵轴按数据自适应（上限不固定为 10），刻度含 0 且 0 以上有正刻度
        self.assertGreater(data.y_upper, 0.0)
        self.assertGreaterEqual(data.y_upper, 4.0)
        self.assertIn(0.0, data.y_ticks)
        self.assertTrue(any(t > 0 for t in data.y_ticks))
        for v in (data.y_lower, data.y_upper, data.y_step):
            self.assertAlmostEqual(v / 10.0, round(v / 10.0), places=9)
        for series in data.series:
            for cp in series.points:
                res = next(r for r in e.v_block(cp.round_no).results
                           if r.point == series.point)
                self.assertAlmostEqual(cp.value, res.cum_h, places=9)
        jc1 = data.series[0]
        self.assertEqual(jc1.points[0].value, 0.0)
        self.assertAlmostEqual(jc1.points[-1].value, -5.0, places=9)

    def test_horizontal_chart_requires_main_slide_angle(self):
        _, e = self._engine(angle="")
        data = build_chart_data(e, "H", ["JC1"])
        self.assertTrue(data.error)
        self.assertIn(MISSING_MSG, data.error)
        self.assertEqual(data.series, [])
        self.assertFalse(data.has_data)
        # 竖向位移不受主滑方向影响
        vdata = build_chart_data(e, "V", ["JC1"])
        self.assertFalse(vdata.error)
        self.assertEqual(len(vdata.series), 1)

    @staticmethod
    def _assert_axis(test, lower, upper, step, ticks):
        """校验纵轴公共规则：等距、边界为 10 的倍数、包含 0。"""
        test.assertLess(lower, upper)
        test.assertEqual(ticks[0], lower)
        test.assertEqual(ticks[-1], upper)
        test.assertIn(0.0, ticks)
        test.assertGreater(step, 0.0)
        for v in (step, lower, upper):
            test.assertAlmostEqual(v / 10.0, round(v / 10.0), places=9)
        test.assertEqual(len(ticks), int(round((upper - lower) / step)) + 1)
        for a, b in zip(ticks, ticks[1:]):
            test.assertAlmostEqual(b - a, step, places=9)

    def test_horizontal_y_axis_adapts_to_data(self):
        # 水平：下限 < 0 且为 10 的倍数，0 以下至少一个负刻度；间隔按幅值自适应
        lower, upper, step, ticks = compute_y_axis([0.0, 5.0, 357.0], "H")
        self._assert_axis(self, lower, upper, step, ticks)
        self.assertLess(lower, 0.0)
        self.assertTrue(any(t < 0 for t in ticks))
        self.assertGreaterEqual(upper, 357.0)
        self.assertEqual(lower, -50.0)
        self.assertEqual(upper, 400.0)
        self.assertEqual(step, 50.0)
        # 每刻度都有数字文字，只写数字不写单位 mm
        for t in ticks:
            txt = tick_text(t, step)
            self.assertNotIn("mm", txt)
            self.assertTrue(re.match(r"^-?\d+(\.\d+)?$", txt), txt)
        # 小数据幅值：较小间隔 10
        lo2, up2, st2, tk2 = compute_y_axis([0.0, 2.0], "H")
        self._assert_axis(self, lo2, up2, st2, tk2)
        self.assertLess(lo2, 0.0)
        self.assertTrue(any(t < 0 for t in tk2))
        self.assertEqual(st2, 10.0)
        # 数据含较大负值：下限按数据向下扩展
        lo3, up3, st3, tk3 = compute_y_axis([-178.9, 1.8], "H")
        self._assert_axis(self, lo3, up3, st3, tk3)
        self.assertLess(lo3, 0.0)
        self.assertLessEqual(lo3, -178.9)
        self.assertGreaterEqual(up3, 1.8)
        self.assertTrue(any(t < 0 for t in tk3))
        self.assertEqual((lo3, up3, st3), (-180.0, 30.0, 30.0))
        # 数据幅值更大时选用更大间隔
        lo4, up4, st4, tk4 = compute_y_axis([0.0, 2000.0], "H")
        self._assert_axis(self, lo4, up4, st4, tk4)
        self.assertGreater(st4, st3)
        self.assertLess(lo4, 0.0)
        self.assertTrue(any(t < 0 for t in tk4))
        # 全非正 / 全 0 / 空数据：仍保留下限 < 0 与负刻度
        for vals in ([0.0], [-5.0, -2.0], []):
            lo5, up5, st5, tk5 = compute_y_axis(vals, "H")
            self._assert_axis(self, lo5, up5, st5, tk5)
            self.assertLess(lo5, 0.0)
            self.assertTrue(any(t < 0 for t in tk5))

    def test_vertical_y_axis_adapts_to_data(self):
        # 竖向：上限 > 0 且为 10 的倍数，0 以上至少一个正刻度；不再固定最大值 10
        lo, up, st, tk = compute_y_axis([0.0, 2.0, 357.0], "V")
        self._assert_axis(self, lo, up, st, tk)
        self.assertGreater(up, 0.0)
        self.assertTrue(any(t > 0 for t in tk))
        self.assertGreaterEqual(up, 357.0)
        self.assertEqual((lo, up, st), (0.0, 400.0, 50.0))
        # 数据含负值：下限按数据向下扩展，上限仍按数据自适应
        lo2, up2, st2, tk2 = compute_y_axis([-178.9, 1.8], "V")
        self._assert_axis(self, lo2, up2, st2, tk2)
        self.assertGreater(up2, 0.0)
        self.assertLessEqual(lo2, -178.9)
        self.assertTrue(any(t > 0 for t in tk2))
        self.assertEqual((lo2, up2, st2), (-180.0, 30.0, 30.0))
        # 小位移：间隔最小 10；数据均 <= 0 时上限也扩展以保证正刻度
        lo3, up3, st3, tk3 = compute_y_axis([-5.0, 0.0], "V")
        self._assert_axis(self, lo3, up3, st3, tk3)
        self.assertEqual((lo3, up3, st3), (-10.0, 10.0, 10.0))
        self.assertTrue(any(t > 0 for t in tk3))
        # 数据幅值更大时选用更大间隔
        lo4, up4, st4, tk4 = compute_y_axis([0.0, 2000.0], "V")
        self._assert_axis(self, lo4, up4, st4, tk4)
        self.assertGreater(st4, st3)
        self.assertEqual(lo4, 0.0)
        self.assertGreaterEqual(up4, 2000.0)
        # 全部 0 / 空数据仍满足上限 > 0 与正刻度
        for vals in ([0.0, 0.0], []):
            lo5, up5, st5, tk5 = compute_y_axis(vals, "V")
            self._assert_axis(self, lo5, up5, st5, tk5)
            self.assertGreater(up5, 0.0)
            self.assertEqual(lo5, 0.0)
            self.assertTrue(any(t > 0 for t in tk5))

    def test_time_ticks_format_and_endpoints(self):
        start = dt.date(2025, 11, 11)
        end = dt.date(2026, 2, 3)
        ticks = build_time_ticks(start, end)
        self.assertTrue(ticks)
        self.assertEqual(ticks[0].label, "2025/11/11")
        self.assertEqual(ticks[-1].label, "2026/02/03")
        self.assertEqual(ticks[0].day_offset, 0)
        self.assertEqual(ticks[-1].day_offset, (end - start).days)
        for t in ticks:
            self.assertTrue(re.match(r"^\d{4}/\d{2}/\d{2}$", t.label), t.label)
        # 单日数据也能绘制
        one = build_time_ticks(dt.date(2025, 1, 1), dt.date(2025, 1, 1))
        self.assertEqual(len(one), 1)
        self.assertEqual(one[0].label, "2025/01/01")

    def test_selection_real_time_subset(self):
        _, e = self._engine()
        one = build_chart_data(e, "H", ["JC2"])
        self.assertEqual([s.point for s in one.series], ["JC2"])
        two = build_chart_data(e, "H", ["JC1", "JC2"])
        self.assertEqual([s.point for s in two.series], ["JC1", "JC2"])
        none = build_chart_data(e, "H", [])
        self.assertIn("勾选", none.error)
        # 无日期时不能绘制
        db = make_project(self.tmp, {"JC1": {1: (100.0, 200.0), 2: (100.1, 200.1)}},
                          {"JC1": {1: 50.0, 2: 49.9}}, {}, policy="carry",
                          name="无日期图", main_slide_angle="235")
        self.addCleanup(db.close)
        nd = build_chart_data(CalcEngine(db), "H", ["JC1"])
        self.assertFalse(nd.has_data)
        self.assertIn("观测日期", nd.error)

    def test_colors_and_markers_unique(self):
        colors = [palette_color(i) for i in range(36)]
        self.assertEqual(len(set(colors)), 36)
        for c in colors:
            self.assertTrue(re.match(r"^#[0-9A-F]{6}$", c.upper()), c)
        # 实心/空心 与 20 种形状组合，至少支持 40 个不重复点样
        styles = [marker_style(i) for i in range(40)]
        self.assertEqual(len(set(styles)), 40)

    def test_projection_helper(self):
        self.assertIsNone(project_on_direction(1.0, 2.0, None))
        self.assertAlmostEqual(project_on_direction(2.0, 1.0, 90.0), 1.0)
        self.assertAlmostEqual(project_on_direction(2.0, 1.0, 0.0), 2.0)
        self.assertAlmostEqual(project_on_direction(2.0, 1.0, 235.0),
                               2.0 * __import__("math").cos(__import__("math").radians(235.0))
                               + 1.0 * __import__("math").sin(__import__("math").radians(235.0)))


if __name__ == "__main__":
    unittest.main()

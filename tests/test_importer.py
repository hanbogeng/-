# -*- coding: utf-8 -*-
import datetime as dt
import os
import tempfile
import unittest

import openpyxl

from core.importer import (
    ParsedWorkbook,
    find_data_sheets,
    missing_items,
    new_point_messages,
    parse_workbook,
)

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "samples", "示例监测数据.xlsx")


def build_xlsx(path, h_points, v_points, h_dates, n_obs=3):
    """h_points/v_points: {name: {k: value_or_(x,y)}}；h_dates: {k: date 或 '=...' 公式}。"""
    wb = openpyxl.Workbook()
    ws_h = wb.active
    ws_h.title = "水平位移监测数据"
    ws_v = wb.create_sheet("竖向位移监测数据")

    ws_h.cell(1, 1, "观测时间")
    ws_h.cell(2, 1, "点号")
    for k in range(1, n_obs + 1):
        c = 2 * k
        if k == 1:
            ws_h.cell(1, c, h_dates[1])
        else:
            prev = c - 2
            ws_h.cell(1, c, f"={ws_h.cell(1, prev).coordinate}+1")
        ws_h.cell(2, c, "初始值" if k == 1 else f"第{k}次")
        ws_h.cell(3, c, "X")
        ws_h.cell(3, c + 1, "Y")
    for r, (name, mp) in enumerate(h_points.items(), start=4):
        ws_h.cell(r, 1, name)
        for k, val in mp.items():
            x, y = val
            if x is not None:
                ws_h.cell(r, 2 * k, x)
            if y is not None:
                ws_h.cell(r, 2 * k + 1, y)

    ws_v.cell(1, 1, "点名")
    ws_v.cell(1, 2, "初始值")
    for k in range(2, n_obs + 1):
        ws_v.cell(1, k + 1, f"观测值{k}")
    for r, (name, mp) in enumerate(v_points.items(), start=2):
        ws_v.cell(r, 1, name)
        for k, val in mp.items():
            ws_v.cell(r, k + 1, val)
    wb.save(path)


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jcimp_")

    def _path(self, name):
        return os.path.join(self.tmp, name)

    def test_parse_basic_with_formula_dates_and_missing(self):
        h = {
            "JC1": {1: ("100.0000", "200.0000"), 2: ("100.0020", "200.0010"), 3: ("100.0040", "200.0020")},
            "JC2": {1: ("100.0000", "200.0000"), 3: ("100.0100", "200.0100")},
            "JC3": {2: ("100.1000", "200.1000"), 3: ("100.1030", "200.1010")},
        }
        v = {
            "JC1": {1: "50.0000", 2: "49.9980", 3: "49.9970"},
            "JC2": {1: "40.0000", 2: "39.9900"},
            "JC3": {2: "30.0000", 3: "30.0040"},
        }
        path = self._path("ok.xlsx")
        build_xlsx(path, h, v, {1: dt.date(2025, 3, 1)})

        p = parse_workbook(path)
        self.assertEqual(p.issues, [])
        self.assertTrue(p.ok)
        self.assertEqual((p.h_max_obs, p.v_max_obs), (3, 3))
        self.assertEqual(p.dates, {1: "2025-03-01", 2: "2025-03-02", 3: "2025-03-03"})
        self.assertEqual(p.h["JC1"][2], (100.002, 200.001))
        self.assertNotIn(2, p.h["JC2"])
        self.assertEqual(min(p.h["JC3"]), 2)
        self.assertEqual(p.v["JC1"][1], 50.0)
        self.assertEqual(p.v["JC2"], {1: 40.0, 2: 39.99})

        # 缺失：JC2 水平缺第2次；JC2 竖向缺第3次
        miss = missing_items(p)
        got = {(m.point, tuple(m.obs), tuple(m.types)) for m in miss}
        self.assertEqual(got, {("JC2", (2,), ("水平位移",)), ("JC2", (3,), ("竖向位移",))})
        self.assertIn("JC2 的第2次观测缺失（水平位移）", [m.message() for m in miss])

        # 新增点：JC3 自第2次开始
        msgs = new_point_messages(p)
        self.assertEqual(msgs, ["于第2次检测开始，新增JC3（水平位移、竖向位移）"])

    def test_invalid_chars_report_location_and_point(self):
        h = {
            "JC1": {1: ("100.0000", "200.0000"), 2: ("100.00a", " 200.0010"), 3: ("100.0040", None)},
            "JC2": {1: ("100.0000", "200.0000"), 2: ("100.0020", "200.0010")},
        }
        v = {
            "JC1": {1: "50.0000", 2: "-49.9", 3: "49.9970"},
            "P1": {1: "40.0000"},
        }
        path = self._path("bad.xlsx")
        build_xlsx(path, h, v, {1: dt.date(2025, 3, 1)})
        p = parse_workbook(path)
        self.assertFalse(p.ok)
        rows = [i.as_row() for i in p.issues]
        by_cell = {r[1]: r for r in rows if r[0] == "水平位移监测数据"}
        # JC1 位于第 4 行：第2次 X 在 D4，第2次 Y 在 E4
        self.assertIn("D4", by_cell)
        self.assertEqual(by_cell["D4"][2], "JC1")
        self.assertEqual(by_cell["D4"][3], "第2次")
        self.assertEqual(by_cell["D4"][4], "100.00a")
        self.assertIn("“a”", by_cell["D4"][5])
        self.assertIn("E4", by_cell)  # 前导空格
        self.assertIn("空格", by_cell["E4"][5])
        # 第3次只填 X 没填 Y：坐标不完整
        self.assertIn("G4", by_cell)
        self.assertIn("缺少 Y", by_cell["G4"][5])
        # 竖向表：JC1 第2次 -49.9；P1 点名不合法
        vrows = [r for r in rows if r[0] == "竖向位移监测数据"]
        texts = "\n".join(str(r) for r in vrows)
        self.assertIn("负号“-”", texts)
        self.assertIn("JC1", texts)
        self.assertIn("P1", texts)
        self.assertIn("点号命名不符合规则", texts)

    def test_sheet_detection(self):
        wb = openpyxl.Workbook()
        wb.active.title = "水平位移监测数据"
        wb.create_sheet("竖向位移监测数据")
        self.assertEqual(find_data_sheets(wb), ("水平位移监测数据", "竖向位移监测数据"))
        wb2 = openpyxl.Workbook()
        wb2.active.title = "水平位移监测报表"
        self.assertEqual(find_data_sheets(wb2), (None, None))
        path = self._path("nosheet.xlsx")
        wb2.save(path)
        p = parse_workbook(path)
        self.assertEqual(len(p.issues), 1)
        self.assertIn("未找到", p.issues[0].problem)
        self.assertFalse(p.ok)

    def test_sample_workbook(self):
        self.assertTrue(os.path.isfile(SAMPLE), SAMPLE)
        p = parse_workbook(SAMPLE)
        self.assertEqual(p.issues, [])
        self.assertEqual((p.h_max_obs, p.v_max_obs), (84, 84))
        self.assertEqual(len(p.h), 26)
        self.assertEqual(len(p.v), 26)
        self.assertEqual(p.dates[1], "2025-11-11")
        self.assertEqual(p.dates[84], "2026-02-02")
        miss = missing_items(p)
        self.assertEqual(len(miss), 1)
        self.assertEqual(miss[0].point, "JC6")
        self.assertEqual(miss[0].obs, [10, 11, 12, 13])
        self.assertEqual(miss[0].message(), "JC6 的第10、11、12、13次观测缺失（水平位移、竖向位移）")
        msgs = new_point_messages(p)
        self.assertEqual(len(msgs), 5)
        self.assertEqual(msgs[0], "于第12次检测开始，新增JC17、JC18、JC19、JC20（水平位移、竖向位移）")
        self.assertEqual(msgs[-1], "于第47次检测开始，新增JC26（水平位移、竖向位移）")
        self.assertEqual(p.h["JC17"].keys(), set(range(12, 85)) - {10, 11})


if __name__ == "__main__":
    unittest.main()

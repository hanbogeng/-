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


def build_xlsx(path, h_points, v_points, h_dates, n_obs=3, start_round=1):
    """h_points/v_points: {name: {k: value_or_(x,y)}}；h_dates: {k: date 或 '=...' 公式}。

    start_round 可构造从第 N 次开始的分段提交表格（水平 第N次 / 竖向 观测值N）。
    """
    rounds = list(range(start_round, start_round + n_obs))
    wb = openpyxl.Workbook()
    ws_h = wb.active
    ws_h.title = "水平位移监测数据"
    ws_v = wb.create_sheet("竖向位移监测数据")

    ws_h.cell(1, 1, "观测时间")
    ws_h.cell(2, 1, "点号")
    for i, k in enumerate(rounds):
        c = 2 * (i + 1)
        if i == 0:
            ws_h.cell(1, c, h_dates.get(k, h_dates.get(1)))
        else:
            prev = c - 2
            ws_h.cell(1, c, f"={ws_h.cell(1, prev).coordinate}+1")
        ws_h.cell(2, c, "初始值" if k == 1 else f"第{k}次")
        ws_h.cell(3, c, "X")
        ws_h.cell(3, c + 1, "Y")
    for r, (name, mp) in enumerate(h_points.items(), start=4):
        ws_h.cell(r, 1, name)
        for k, val in mp.items():
            if k not in rounds:
                continue
            x, y = val
            c = 2 * (rounds.index(k) + 1)
            if x is not None:
                ws_h.cell(r, c, x)
            if y is not None:
                ws_h.cell(r, c + 1, y)

    ws_v.cell(1, 1, "点名")
    for i, k in enumerate(rounds):
        ws_v.cell(1, i + 2, "初始值" if k == 1 else f"观测值{k}")
    for r, (name, mp) in enumerate(v_points.items(), start=2):
        ws_v.cell(r, 1, name)
        for k, val in mp.items():
            if k not in rounds:
                continue
            ws_v.cell(r, rounds.index(k) + 2, val)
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

    def test_parse_split_workbook_starting_at_round_14(self):
        """分段提交：表头从第14次开始（水平 第14次 / 竖向 观测值14）应按绝对期次解析。"""
        rounds = [14, 15, 16]
        h = {
            "JC1": {14: ("100.0000", "200.0000"), 15: ("100.0020", "200.0010"),
                    16: ("100.0040", "200.0020")},
            "JC2": {14: ("100.0000", "200.0000"), 16: ("100.0100", "200.0100")},
            "JC3": {15: ("100.1000", "200.1000"), 16: ("100.1030", "200.1010")},
            "JC4": {},
        }
        v = {
            "JC1": {14: "50.0000", 15: "49.9980", 16: "49.9970"},
            "JC2": {14: "40.0000", 16: "39.9800"},
            "JC3": {15: "30.0000", 16: "30.0040"},
            "JC4": {},
        }
        path = self._path("split14.xlsx")
        build_xlsx(path, h, v, {14: dt.date(2025, 3, 1)}, n_obs=3, start_round=14)
        p = parse_workbook(path)
        self.assertEqual(p.issues, [])
        self.assertEqual(p.warnings, [])
        self.assertEqual(p.h_span(), (14, 16))
        self.assertEqual(p.v_span(), (14, 16))
        self.assertEqual(p.h_max_obs, 16)
        self.assertEqual(p.v_max_obs, 16)
        self.assertNotIn(13, p.h["JC1"])
        self.assertEqual(p.h["JC1"][15], (100.002, 200.001))
        self.assertEqual(p.v["JC1"][15], 49.998)
        self.assertEqual(p.dates, {14: "2025-03-01", 15: "2025-03-02", 16: "2025-03-03"})
        self.assertEqual(p.h_present_points, ["JC1", "JC2", "JC3", "JC4"])
        self.assertEqual(p.v_present_points, ["JC1", "JC2", "JC3", "JC4"])
        # JC2 第15次缺失、JC4 尚未开始监测（第14～16次整行空白不应误报）
        miss = missing_items(p)
        got = {(m.point, tuple(m.obs), tuple(m.types)) for m in miss}
        self.assertEqual(got, {
            ("JC2", (15,), ("水平位移", "竖向位移")),
        })
        # 新点提示：全量导入（无已有点）时 JC1/JC2 因首个出现在第14次也视为新增；
        # 已有工程（JC1/JC2 已存在）时只提示 JC3
        self.assertIn("于第14次检测开始，新增JC1、JC2", new_point_messages(p)[0])
        self.assertEqual(
            new_point_messages(p, existing_points={"JC1", "JC2"}),
            ["于第15次检测开始，新增JC3（水平位移、竖向位移）"],
        )
        # 已有旧点 JC4 在本文件覆盖范围内整行空白 → 应提示缺失
        miss2 = missing_items(p, existing_starts={
            "H": {"JC1": 1, "JC2": 1, "JC3": 15, "JC4": 1},
            "V": {"JC1": 1, "JC2": 1, "JC3": 15, "JC4": 1},
        })
        got2 = {(m.point, tuple(m.obs), tuple(m.types)) for m in miss2}
        self.assertIn(("JC4", (14, 15, 16), ("水平位移", "竖向位移")), got2)
        self.assertIn(("JC2", (15,), ("水平位移", "竖向位移")), got2)

    def test_vertical_header_typo_aligns_by_column_order(self):
        """竖向表头个别期次笔误/重复时按首列表头起始期次逐列对齐，不影响数据归属。"""
        path = self._path("vtypo.xlsx")
        h = {"JC1": {14: ("100", "200"), 15: ("100.002", "200.001"), 16: ("100.004", "200.002")}}
        v = {"JC1": {14: "50.0000", 15: "49.9980", 16: "49.9970"}}
        build_xlsx(path, h, v, {14: dt.date(2025, 3, 1)}, n_obs=3, start_round=14)
        wb = openpyxl.load_workbook(path)
        ws_v = wb["竖向位移监测数据"]
        ws_v.cell(1, 3, "观测值14")  # 原本“观测值15”，模拟源表笔误
        wb.save(path)
        p = parse_workbook(path)
        self.assertEqual(p.issues, [])
        self.assertTrue(any("逐列对齐" in w for w in p.warnings), p.warnings)
        self.assertEqual(p.v_span(), (14, 16))
        self.assertEqual(p.v["JC1"][15], 49.998)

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

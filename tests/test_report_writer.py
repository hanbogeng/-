# -*- coding: utf-8 -*-
import math
import os
import shutil
import tempfile
import unittest

import openpyxl

from core.calculator import CalcEngine
from core.calculator import excel_round
from core.report_writer import generate_report
from tests.support import base_dataset, make_project

C235 = math.cos(math.radians(235.0))
C145 = math.cos(math.radians(145.0))


def find_blocks(ws, title, data_offset=7):
    """按标题行切块，返回 [(起始行, 期次, 数据起始行, 点位列表)]。"""
    out = []
    r = 1
    while r <= ws.max_row:
        if ws.cell(r, 1).value == title:
            k = ws.cell(r + 1, 1).value
            data_start = r + data_offset
            pts = []
            rr = data_start
            while rr <= ws.max_row:
                v = ws.cell(rr, 1).value
                if v is None or not str(v).startswith("JC"):
                    break
                pts.append(str(v))
                rr += 1
            out.append((r, k, data_start, pts))
        r += 1
    return out


class ReportWriterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="jcrep_")
        self.h, self.v, self.dates = base_dataset()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _db(self, policy="carry", h=None, v=None):
        hh = self.h if h is None else h
        vv = self.v if v is None else v
        db = make_project(self.tmp, hh, vv, self.dates, policy=policy, name=f"报表_{policy}")
        self.addCleanup(db.close)
        return db

    def test_full_report_structure(self):
        db = self._db("carry")
        path = os.path.join(self.tmp, "报表.xlsx")
        info = generate_report(db, path, 1, 4)
        self.assertTrue(os.path.isfile(path))
        self.assertEqual((info["h_blocks"], info["v_blocks"]), (4, 4))
        self.assertEqual((info["first_round"], info["last_round"]), (1, 4))

        wb = openpyxl.load_workbook(path)
        self.assertEqual(wb.sheetnames, ["水平位移监测报表", "竖向位移监测报表"])
        ws_h, ws_v = wb["水平位移监测报表"], wb["竖向位移监测报表"]

        # 页面设置
        self.assertEqual(ws_h.page_setup.orientation, "landscape")
        self.assertEqual(ws_v.page_setup.orientation, "portrait")
        self.assertEqual(str(ws_h.page_setup.paperSize), "9")
        self.assertEqual(int(ws_h.page_setup.scale), 80)
        self.assertEqual(int(ws_v.page_setup.scale), 80)
        self.assertIn("$A$1:$M$", ws_h.print_area)
        self.assertIn("$A$1:$G$", ws_v.print_area)

        hb = find_blocks(ws_h, "水平位移监测数据报表")
        vb = find_blocks(ws_v, "竖向位移监测数据报表", 5)
        self.assertEqual([b[1] for b in hb], [1, 2, 3, 4])
        self.assertEqual(hb[0][3], ["JC1", "JC2"])
        self.assertEqual(hb[1][3], ["JC1", "JC2"])
        self.assertEqual(hb[2][3], ["JC1", "JC2", "JC3"])
        self.assertEqual([b[1] for b in vb], [1, 2, 3, 4])

        # 分页符：每块后一个，最后一块不设
        self.assertEqual(len(ws_h.row_breaks.brk), 3)
        self.assertEqual(len(ws_v.row_breaks.brk), 3)
        self.assertEqual([b.id for b in ws_h.row_breaks.brk], [hb[i + 1][0] - 1 for i in range(3)])

        # 水平第 3 次块：标题、期次格式、表头、数据
        r0 = hb[2][0]
        self.assertEqual(ws_h.cell(r0, 1).value, "水平位移监测数据报表")
        round_cell = ws_h.cell(r0 + 1, 1)
        self.assertEqual(round_cell.value, 3)
        self.assertEqual(round_cell.number_format, '"第"General"次"')
        self.assertIn("项目名称：报表_carry", ws_h.cell(r0 + 2, 1).value)
        self.assertIn("天气：", ws_h.cell(r0 + 2, 8).value)
        self.assertIn("观测日期：2025年1月6日", ws_h.cell(r0 + 3, 8).value)
        self.assertEqual(ws_h.cell(r0 + 4, 2).value, "水平位移监测数据")
        self.assertEqual(ws_h.cell(r0 + 4, 8).value, "数据分析")
        self.assertEqual(ws_h.cell(r0 + 5, 2).value, "初始值")
        self.assertEqual(ws_h.cell(r0 + 5, 4).value, "本次监测值")
        self.assertEqual(ws_h.cell(r0 + 5, 6).value, "上次监测值")
        self.assertEqual(ws_h.cell(r0 + 5, 12).value, "换算至主滑方向")
        self.assertEqual(ws_h.cell(r0 + 6, 1).value, "点号")
        self.assertEqual(ws_h.cell(r0 + 6, 13).value, "平均变化速率（mm/d）")

        # 数据行 JC1 第3次：初始X/Y、本次X/Y、上次X/Y、本次位移、累计、主滑、速率
        ds = hb[2][2]
        row = ds
        self.assertEqual(ws_h.cell(row, 1).value, "JC1")
        self.assertAlmostEqual(ws_h.cell(row, 2).value, 100.0)
        self.assertAlmostEqual(ws_h.cell(row, 4).value, 100.004)
        self.assertAlmostEqual(ws_h.cell(row, 6).value, 100.002)
        self.assertAlmostEqual(ws_h.cell(row, 8).value, 2.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 10).value, 4.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 12).value, 4.0 * C235 + 2.0 * C145, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 13).value,
                               excel_round(abs(4.0 * C235 + 2.0 * C145), 1) / 5.0, places=6)
        self.assertEqual(ws_h.cell(row, 2).number_format, "0.0000_ ")
        self.assertEqual(ws_h.cell(row, 12).number_format, "0.0_ ")
        self.assertEqual(ws_h.cell(row, 13).number_format, "0.00_ ")

        # 新增点 JC3 第3次：仅初始值
        row3 = ds + 2
        self.assertEqual(ws_h.cell(row3, 1).value, "JC3")
        self.assertAlmostEqual(ws_h.cell(row3, 2).value, 100.1)
        self.assertAlmostEqual(ws_h.cell(row3, 3).value, 200.1)
        for c in range(4, 14):
            self.assertIsNone(ws_h.cell(row3, c).value, f"col {c}")
        # 第4次 JC3 正常计算
        ds4 = hb[3][2]
        row4 = ds4 + 2
        self.assertEqual(ws_h.cell(row4, 1).value, "JC3")
        self.assertAlmostEqual(ws_h.cell(row4, 8).value, 3.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row4, 10).value, 3.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row4, 12).value, 3.0 * C235 + 1.0 * C145, places=6)

        # 第2次 carry：JC2 行照常打印（延续上次，本次位移 0）
        ds2 = hb[1][2]
        self.assertEqual(ws_h.cell(ds2 + 1, 1).value, "JC2")
        self.assertAlmostEqual(ws_h.cell(ds2 + 1, 4).value, 100.0)
        self.assertAlmostEqual(ws_h.cell(ds2 + 1, 8).value, 0.0)
        self.assertAlmostEqual(ws_h.cell(ds2 + 1, 12).value, 0.0)

        # 说明与数据分析（跨两行合并）
        e = CalcEngine(db)
        blk = e.h_block(3)
        rs = ds + len(hb[2][3])
        self.assertEqual(ws_h.cell(rs, 1).value, "说明")
        self.assertEqual(ws_h.cell(rs, 2).value, blk.note_text)
        self.assertEqual(ws_h.cell(rs, 7).value, "数据分析")
        self.assertEqual(ws_h.cell(rs, 8).value, blk.analysis_text)
        merged = {str(m) for m in ws_h.merged_cells.ranges}
        self.assertIn(f"B{rs}:F{rs + 1}", merged)
        self.assertIn(f"H{rs}:M{rs + 1}", merged)
        # 页脚
        rl = rs + 2
        self.assertIn("监测负责人：", ws_h.cell(rl, 1).value)
        self.assertIn("监测单位：", ws_h.cell(rl, 7).value)

        # 竖向第 3 次：表头与数据（JC1 本次/上次/本次位移/累计/速率）
        r0v = vb[2][0]
        self.assertEqual(ws_v.cell(r0v + 4, 1).value, "点号")
        self.assertEqual(ws_v.cell(r0v + 4, 5).value, "本次位移量（mm）")
        dsv = vb[2][2]
        self.assertEqual(ws_v.cell(dsv, 1).value, "JC1")
        self.assertAlmostEqual(ws_v.cell(dsv, 2).value, 50.0)
        self.assertAlmostEqual(ws_v.cell(dsv, 3).value, 49.997)
        self.assertAlmostEqual(ws_v.cell(dsv, 4).value, 49.998)
        self.assertAlmostEqual(ws_v.cell(dsv, 5).value, -1.0, places=6)
        self.assertAlmostEqual(ws_v.cell(dsv, 6).value, -3.0, places=6)
        self.assertAlmostEqual(ws_v.cell(dsv, 7).value, 3.0 / 5.0, places=6)
        # 竖向 JC3 第3次新增点仅初始值
        self.assertEqual(ws_v.cell(dsv + 2, 1).value, "JC3")
        self.assertAlmostEqual(ws_v.cell(dsv + 2, 2).value, 30.0)
        for c in range(3, 8):
            self.assertIsNone(ws_v.cell(dsv + 2, c).value)
        # 竖向第 1 次初始值采集文本
        rv1 = vb[0][0]
        n1 = len(vb[0][3])
        self.assertIn("本次为初始值采集", ws_v.cell(vb[0][2] + n1, 5).value or "")
        self.assertIn("规定沉降为负，反之为正。", ws_v.cell(vb[0][2] + n1, 2).value or "")

    def test_blank_policy_missing_rows_printed_as_point_only(self):
        db = self._db("blank")
        path = os.path.join(self.tmp, "blank.xlsx")
        generate_report(db, path, 2, 2)
        wb = openpyxl.load_workbook(path)
        ws_h = wb["水平位移监测报表"]
        hb = find_blocks(ws_h, "水平位移监测数据报表")
        self.assertEqual(len(hb), 1)
        self.assertEqual(hb[0][1], 2)
        ds = hb[0][2]
        # JC2 留空：仅点号
        self.assertEqual(ws_h.cell(ds + 1, 1).value, "JC2")
        for c in range(2, 14):
            self.assertIsNone(ws_h.cell(ds + 1, c).value, f"col {c}")
        # 说明中含缺失备注
        rs = ds + len(hb[0][3])
        self.assertIn("JC2第2次观测缺失（留空）", ws_h.cell(rs, 2).value)
        # 竖向第2次无缺失，仍应输出
        ws_v = wb["竖向位移监测报表"]
        vb = find_blocks(ws_v, "竖向位移监测数据报表", 5)
        self.assertEqual([b[1] for b in vb], [2])
        self.assertEqual(vb[0][3], ["JC1", "JC2"])

    def test_subset_range_and_marks(self):
        db = self._db("carry")
        db.set_mark("H", 4, "JC1", "疑似扰动")
        path = os.path.join(self.tmp, "subset.xlsx")
        info = generate_report(db, path, 2, 3)
        self.assertEqual((info["h_blocks"], info["v_blocks"]), (2, 2))
        self.assertEqual((info["first_round"], info["last_round"]), (2, 3))
        wb = openpyxl.load_workbook(path)
        ws_h = wb["水平位移监测报表"]
        hb = find_blocks(ws_h, "水平位移监测数据报表")
        self.assertEqual([b[1] for b in hb], [2, 3])
        self.assertEqual(len(ws_h.row_breaks.brk), 1)
        # 每期累计仍从初始值起算（第3次 JC1 累计 4.0）
        self.assertAlmostEqual(ws_h.cell(hb[1][2], 10).value, 4.0, places=6)

        # 标记异常写入说明
        path2 = os.path.join(self.tmp, "marked.xlsx")
        generate_report(db, path2, 4, 4)
        wb2 = openpyxl.load_workbook(path2)
        ws2 = wb2["水平位移监测报表"]
        hb2 = find_blocks(ws2, "水平位移监测数据报表")
        ds = hb2[0][2]
        rs = ds + len(hb2[0][3])
        note = ws2.cell(rs, 2).value
        self.assertIn("异常标记：JC1（疑似扰动）", note)

    def test_only_one_type_present(self):
        db = self._db("carry", v={})
        path = os.path.join(self.tmp, "h_only.xlsx")
        info = generate_report(db, path, 1, 4)
        self.assertEqual((info["h_blocks"], info["v_blocks"]), (4, 0))
        wb = openpyxl.load_workbook(path)
        ws_v = wb["竖向位移监测报表"]
        self.assertEqual(ws_v.cell(1, 1).value, "竖向位移监测数据报表")
        self.assertIn("所选范围内无该类型监测数据", ws_v.cell(3, 1).value)

    def test_no_data_in_range(self):
        db = self._db("carry")
        path = os.path.join(self.tmp, "none.xlsx")
        info = generate_report(db, path, 10, 12)
        self.assertEqual((info["h_blocks"], info["v_blocks"]), (0, 0))
        self.assertIsNone(info["first_round"])
        wb = openpyxl.load_workbook(path)
        self.assertIn("所选范围内无该类型监测数据", wb["水平位移监测报表"].cell(3, 1).value)


if __name__ == "__main__":
    unittest.main()

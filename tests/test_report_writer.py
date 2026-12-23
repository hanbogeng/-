# -*- coding: utf-8 -*-
import math
import os
import re
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

import openpyxl

from core.calculator import CalcEngine
from core.calculator import excel_round
from core.report_writer import generate_report
from tests.support import base_dataset, make_project

C235 = math.cos(math.radians(235.0))
C145 = math.cos(math.radians(145.0))


def raw_sheet_borders(path, sheet_xml):
    """直接读取 xlsx 内保存的每个单元格边框（绕开 openpyxl 读取合并区域时的样式覆盖）。"""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        styles = ET.fromstring(z.read("xl/styles.xml"))
        borders = []
        for b in styles.find(ns + "borders"):
            sides = {}
            for sn in ("left", "right", "top", "bottom"):
                el = b.find(ns + sn)
                if el is None or el.get("style") is None:
                    sides[sn] = (None, None)
                else:
                    col = el.find(ns + "color")
                    sides[sn] = (el.get("style"),
                                 col.get("rgb") if col is not None else None)
            borders.append(sides)
        xfs = [int(xf.get("borderId", "0")) for xf in styles.find(ns + "cellXfs")]
        sheet = ET.fromstring(z.read(sheet_xml))
        out = {}
        for row in sheet.find(ns + "sheetData"):
            r = int(row.get("r"))
            for c in row:
                letters = re.match(r"[A-Z]+", c.get("r")).group(0)
                col = 0
                for ch in letters:
                    col = col * 26 + ord(ch) - 64
                out[(r, col)] = borders[xfs[int(c.get("s", "0"))]]
        return out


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
        # 速率 = |未修约主滑方向位移| ÷ (2025-01-06 − 2025-01-01 = 5 天)
        self.assertAlmostEqual(ws_h.cell(row, 13).value,
                               abs(4.0 * C235 + 2.0 * C145) / 5.0, places=6)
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

    def test_outer_border_on_every_edge_cell_raw_xml(self):
        """回归：外框粗蓝线须写满合并区域每行/每列的边缘单元格；内部（含表头页脚）为黑色细线。"""
        db = self._db("carry")
        path = os.path.join(self.tmp, "raw_border.xlsx")
        generate_report(db, path, 1, 4)
        blue = ("thick", "2E75B6")
        thin = ("thin", "000000")

        def norm(side):
            style, rgb = side
            if style is None:
                return (None, None)
            return (style, str(rgb).upper()[-6:])

        wb = openpyxl.load_workbook(path)
        ws_h, ws_v = wb["水平位移监测报表"], wb["竖向位移监测报表"]
        hb = find_blocks(ws_h, "水平位移监测数据报表")
        vb = find_blocks(ws_v, "竖向位移监测数据报表", 5)
        self.assertEqual((len(hb), len(vb)), (4, 4))
        raw_h = raw_sheet_borders(path, "xl/worksheets/sheet1.xml")
        raw_v = raw_sheet_borders(path, "xl/worksheets/sheet2.xml")

        for (r0, k, ds, pts) in hb:
            rl = ds + len(pts) + 2
            self.assertEqual(ws_h.cell(r0 + 1, 1).value, k)
            self.assertIn("项目名称：", ws_h.cell(r0 + 2, 1).value)
            self.assertIn("天气：", ws_h.cell(r0 + 2, 8).value)
            self.assertIn("观测：", ws_h.cell(r0 + 3, 1).value)
            self.assertIn("观测日期：", ws_h.cell(r0 + 3, 8).value)
            self.assertEqual(ws_h.cell(rl, 1).value, "监测负责人：")
            self.assertTrue(str(ws_h.cell(rl, 7).value).startswith("监测单位：XXXX有限责任公司"))
            for c in range(1, 14):
                self.assertEqual(norm(raw_h[(r0, c)]["top"]), blue, f"H k={k} top c={c}")
                self.assertEqual(norm(raw_h[(rl, c)]["bottom"]), blue, f"H k={k} bottom c={c}")
            for r in range(r0, rl + 1):
                self.assertEqual(norm(raw_h[(r, 1)]["left"]), blue, f"H k={k} left r={r}")
                self.assertEqual(norm(raw_h[(r, 13)]["right"]), blue, f"H k={k} right r={r}")
                if r > r0:
                    self.assertEqual(norm(raw_h[(r, 1)]["top"]), thin, f"H k={k} c1 top r={r}")
                    self.assertEqual(norm(raw_h[(r, 13)]["top"]), thin, f"H k={k} M top r={r}")
                    self.assertEqual(norm(raw_h[(r, 1)]["right"]), thin, f"H k={k} c1 right r={r}")
                    self.assertEqual(norm(raw_h[(r, 13)]["left"]), thin, f"H k={k} M left r={r}")
                if r0 < r < rl:
                    self.assertEqual(norm(raw_h[(r, 1)]["bottom"]), thin, f"H k={k} c1 bot r={r}")
                    self.assertEqual(norm(raw_h[(r, 13)]["bottom"]), thin, f"H k={k} M bot r={r}")
            # 中间所有单元格（含表头/数据/说明/合并区域内部）均为黑色细线
            for r in range(r0 + 1, rl):
                for c in range(2, 13):
                    b = raw_h[(r, c)]
                    for sn in ("left", "right", "top", "bottom"):
                        self.assertEqual(norm(b[sn]), thin, f"H k={k} r={r} c={c} {sn}")
            # 页脚内部：除下边/右边外框外为黑色细线
            for c in range(2, 13):
                b = raw_h[(rl, c)]
                for sn in ("left", "right", "top"):
                    self.assertEqual(norm(b[sn]), thin, f"H footer k={k} c={c} {sn}")
                self.assertEqual(norm(b["bottom"]), blue, f"H footer k={k} c={c} bottom")
            self.assertEqual(norm(raw_h[(rl, 1)]["right"]), thin)
            self.assertEqual(norm(raw_h[(rl, 13)]["left"]), thin)

        for (r0, k, ds, pts) in vb:
            rl = ds + len(pts) + 2
            self.assertEqual(ws_v.cell(r0 + 1, 1).value, k)
            self.assertIn("项目名称：", ws_v.cell(r0 + 2, 1).value)
            self.assertIn("天气：", ws_v.cell(r0 + 2, 6).value)
            self.assertIn("观测：", ws_v.cell(r0 + 3, 1).value)
            self.assertIn("观测日期：", ws_v.cell(r0 + 3, 6).value)
            self.assertEqual(ws_v.cell(rl, 1).value, "监测负责人：")
            self.assertTrue(str(ws_v.cell(rl, 4).value).startswith("监测单位："))
            for c in range(1, 8):
                self.assertEqual(norm(raw_v[(r0, c)]["top"]), blue, f"V k={k} top c={c}")
                self.assertEqual(norm(raw_v[(rl, c)]["bottom"]), blue, f"V k={k} bottom c={c}")
            for r in range(r0, rl + 1):
                self.assertEqual(norm(raw_v[(r, 1)]["left"]), blue, f"V k={k} left r={r}")
                self.assertEqual(norm(raw_v[(r, 7)]["right"]), blue, f"V k={k} right r={r}")
                if r > r0:
                    self.assertEqual(norm(raw_v[(r, 1)]["top"]), thin, f"V k={k} c1 top r={r}")
                    self.assertEqual(norm(raw_v[(r, 7)]["top"]), thin, f"V k={k} G top r={r}")
                    self.assertEqual(norm(raw_v[(r, 1)]["right"]), thin, f"V k={k} c1 right r={r}")
                    self.assertEqual(norm(raw_v[(r, 7)]["left"]), thin, f"V k={k} G left r={r}")
                if r0 < r < rl:
                    self.assertEqual(norm(raw_v[(r, 1)]["bottom"]), thin, f"V k={k} c1 bot r={r}")
                    self.assertEqual(norm(raw_v[(r, 7)]["bottom"]), thin, f"V k={k} G bot r={r}")
            for r in range(r0 + 1, rl):
                for c in range(2, 7):
                    b = raw_v[(r, c)]
                    for sn in ("left", "right", "top", "bottom"):
                        self.assertEqual(norm(b[sn]), thin, f"V k={k} r={r} c={c} {sn}")
            for c in range(2, 7):
                b = raw_v[(rl, c)]
                for sn in ("left", "right", "top"):
                    self.assertEqual(norm(b[sn]), thin, f"V footer k={k} c={c} {sn}")
                self.assertEqual(norm(b["bottom"]), blue, f"V footer k={k} c={c} bottom")
            self.assertEqual(norm(raw_v[(rl, 1)]["right"]), thin)
            self.assertEqual(norm(raw_v[(rl, 7)]["left"]), thin)
        wb.close()

        # 设置监测负责人后写入该值
        db.set_meta({"leader": "张三"})
        path2 = os.path.join(self.tmp, "负责人.xlsx")
        generate_report(db, path2, 2, 2)
        wb2 = openpyxl.load_workbook(path2)
        ws_h2 = wb2["水平位移监测报表"]
        hb2 = find_blocks(ws_h2, "水平位移监测数据报表")
        self.assertEqual(ws_h2.cell(hb2[0][2] + len(hb2[0][3]) + 2, 1).value, "监测负责人：张三")
        ws_v2 = wb2["竖向位移监测报表"]
        vb2 = find_blocks(ws_v2, "竖向位移监测数据报表", 5)
        self.assertEqual(ws_v2.cell(vb2[0][2] + len(vb2[0][3]) + 2, 1).value, "监测负责人：张三")
        wb2.close()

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

    def test_blank_policy_resumed_keeps_cumulative(self):
        """留空策略：中断后恢复首期以新观测值为初始值、上次/本次位移留空、累计延续中断前值。"""
        db = self._db("blank")
        path = os.path.join(self.tmp, "blank_resume.xlsx")
        generate_report(db, path, 1, 4)
        wb = openpyxl.load_workbook(path)
        ws_h = wb["水平位移监测报表"]
        hb = find_blocks(ws_h, "水平位移监测数据报表")
        by_round = {k: (r0, ds, pts) for r0, k, ds, pts in hb}
        # 水平第 3 次：JC2 恢复首期
        r0, ds, pts = by_round[3]
        row = ds + pts.index("JC2")
        self.assertEqual(ws_h.cell(row, 1).value, "JC2")
        self.assertAlmostEqual(ws_h.cell(row, 2).value, 100.010, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 3).value, 200.010, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 4).value, 100.010, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 5).value, 200.010, places=6)
        for c in (6, 7, 8, 9):
            self.assertIsNone(ws_h.cell(row, c).value, f"col {c}")
        self.assertAlmostEqual(ws_h.cell(row, 10).value, 0.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 11).value, 0.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 12).value, 0.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 13).value, 0.0, places=6)
        note = ws_h.cell(ds + len(pts), 2).value
        self.assertIn("JC2第3次观测恢复，初始值已更换，累计位移量延续恢复前的数值", note)
        # 水平第 4 次：以第 3 次为新初始值继续累计
        r0, ds, pts = by_round[4]
        row4 = ds + pts.index("JC2")
        self.assertAlmostEqual(ws_h.cell(row4, 2).value, 100.010, places=6)
        self.assertAlmostEqual(ws_h.cell(row4, 6).value, 100.010, places=6)
        self.assertAlmostEqual(ws_h.cell(row4, 8).value, 2.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row4, 10).value, 2.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row4, 11).value, 10.0, places=6)
        # 竖向第 4 次：JC2 留空缺失后恢复首期
        ws_v = wb["竖向位移监测报表"]
        vb = find_blocks(ws_v, "竖向位移监测数据报表", 5)
        by_v = {k: (r0, ds, pts) for r0, k, ds, pts in vb}
        r0, ds, pts = by_v[4]
        rv = ds + pts.index("JC2")
        self.assertEqual(ws_v.cell(rv, 1).value, "JC2")
        self.assertAlmostEqual(ws_v.cell(rv, 2).value, 39.980, places=6)
        self.assertAlmostEqual(ws_v.cell(rv, 3).value, 39.980, places=6)
        for c in (4, 5):
            self.assertIsNone(ws_v.cell(rv, c).value, f"v col {c}")
        self.assertAlmostEqual(ws_v.cell(rv, 6).value, -10.0, places=6)
        self.assertAlmostEqual(ws_v.cell(rv, 7).value, 10.0 / 9.0, places=6)
        note_v = ws_v.cell(ds + len(pts), 2).value
        self.assertIn("JC2第4次观测恢复，初始值已更换，累计位移量延续恢复前的数值", note_v)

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

    def test_no_main_slide_angle_leaves_horizontal_projection_blank(self):
        db = make_project(self.tmp, self.h, self.v, self.dates, policy="carry",
                          name="未设置主滑方向报表", main_slide_angle="")
        self.addCleanup(db.close)
        path = os.path.join(self.tmp, "noangle.xlsx")
        info = generate_report(db, path, 1, 4)
        self.assertEqual((info["h_blocks"], info["v_blocks"]), (4, 4))
        wb = openpyxl.load_workbook(path)
        ws_h, ws_v = wb["水平位移监测报表"], wb["竖向位移监测报表"]
        hb = find_blocks(ws_h, "水平位移监测数据报表")
        vb = find_blocks(ws_v, "竖向位移监测数据报表", 5)
        # 第2次 JC1：坐标与累计 X/Y 正常写入，但换算至主滑方向位移与平均变化速率留空
        _, r0, ds, pts = hb[1]
        row = ds + pts.index("JC1")
        self.assertAlmostEqual(ws_h.cell(row, 10).value, 2.0, places=6)
        self.assertAlmostEqual(ws_h.cell(row, 11).value, 1.0, places=6)
        self.assertIsNone(ws_h.cell(row, 12).value)
        self.assertIsNone(ws_h.cell(row, 13).value)
        analysis = ws_h.cell(ds + len(pts), 8).value
        self.assertIn("未设置主滑方向", analysis)
        note = ws_h.cell(ds + len(pts), 2).value
        self.assertIn("未设置主滑方向", note)
        # 竖向位移与速率不受主滑方向影响
        _, vr0, vds, vpts = vb[1]
        vrow = vds + vpts.index("JC1")
        self.assertAlmostEqual(ws_v.cell(vrow, 6).value, -2.0, places=6)
        self.assertAlmostEqual(ws_v.cell(vrow, 7).value, 1.0, places=6)
        wb.close()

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

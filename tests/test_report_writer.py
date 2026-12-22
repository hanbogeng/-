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

    def test_header_footer_borders_and_blue_outer_frame(self):
        """回归：表头/页脚行与中间数据区同为黑色细边框；每期报表外围为蓝色中等粗细外框。"""
        db = self._db("carry")
        path = os.path.join(self.tmp, "边框.xlsx")
        generate_report(db, path, 1, 4)
        wb = openpyxl.load_workbook(path)
        ws_h, ws_v = wb["水平位移监测报表"], wb["竖向位移监测报表"]

        def expect(side, style, color_suffix, msg=""):
            self.assertIsNotNone(side, msg)
            self.assertEqual(side.style, style, msg)
            rgb = getattr(side.color, "rgb", None) if side.color is not None else None
            self.assertTrue(str(rgb).upper().endswith(color_suffix), f"{msg} color={rgb}")

        def blue(side, msg=""):
            expect(side, "medium", "2E75B6", msg)

        def thin(side, msg=""):
            expect(side, "thin", "000000", msg)

        hb = find_blocks(ws_h, "水平位移监测数据报表")
        self.assertEqual(len(hb), 4)
        for r0, k, ds, pts in hb:
            n = len(pts)
            rs = ds + n
            rl = rs + 2  # 说明占 2 行，接着是负责人/单位行
            # --- 表头行：黑色细边框（内部边由合并锚点决定，外框边为蓝色）
            # 第X次（合并 A:M）
            a2 = ws_h.cell(r0 + 1, 1)
            self.assertEqual(a2.value, k)
            thin(a2.border.top, f"k={k} 第X次 top")
            thin(a2.border.bottom, f"k={k} 第X次 bottom")
            blue(a2.border.left, f"k={k} 第X次 left")
            blue(a2.border.right, f"k={k} 第X次 right")
            # 项目名称（A:G）与天气（H:M）
            a3 = ws_h.cell(r0 + 2, 1)
            self.assertIn("项目名称：", a3.value)
            thin(a3.border.top, f"k={k} 项目名称 top")
            thin(a3.border.bottom, f"k={k} 项目名称 bottom")
            thin(a3.border.right, f"k={k} 项目名称 right")
            blue(a3.border.left, f"k={k} 项目名称 left")
            h3 = ws_h.cell(r0 + 2, 8)
            self.assertIn("天气：", h3.value)
            thin(h3.border.top, f"k={k} 天气 top")
            thin(h3.border.bottom, f"k={k} 天气 bottom")
            thin(h3.border.left, f"k={k} 天气 left")
            blue(h3.border.right, f"k={k} 天气 right")
            # 观测/计算/校核（A:G）与观测日期（H:M）
            a4 = ws_h.cell(r0 + 3, 1)
            self.assertIn("观测：", a4.value)
            thin(a4.border.top, f"k={k} 观测 top")
            thin(a4.border.bottom, f"k={k} 观测 bottom")
            thin(a4.border.right, f"k={k} 观测 right")
            blue(a4.border.left, f"k={k} 观测 left")
            h4 = ws_h.cell(r0 + 3, 8)
            self.assertIn("观测日期：", h4.value)
            thin(h4.border.top, f"k={k} 日期 top")
            thin(h4.border.bottom, f"k={k} 日期 bottom")
            thin(h4.border.left, f"k={k} 日期 left")
            blue(h4.border.right, f"k={k} 日期 right")
            # --- 页脚行：负责人 + 单位，黑色细边框，负责人默认为空值
            fl = ws_h.cell(rl, 1)
            self.assertEqual(fl.value, "监测负责人：")
            thin(fl.border.top, f"k={k} 负责人 top")
            thin(fl.border.right, f"k={k} 负责人 right")
            blue(fl.border.left, f"k={k} 负责人 left")
            blue(fl.border.bottom, f"k={k} 负责人 bottom")
            fr = ws_h.cell(rl, 7)
            self.assertTrue(str(fr.value).startswith("监测单位：XXXX有限责任公司"))
            thin(fr.border.top, f"k={k} 单位 top")
            thin(fr.border.left, f"k={k} 单位 left")
            blue(fr.border.right, f"k={k} 单位 right")
            blue(fr.border.bottom, f"k={k} 单位 bottom")
            # --- 中间数据区：内部黑色细边框，仅最左/最右列外侧为蓝色
            for r in (r0 + 4, r0 + 5, r0 + 6, ds, rs):
                left_anchor = ws_h.cell(r, 1)
                blue(left_anchor.border.left, f"k={k} r={r} outer left")
            # 二级表头/数据分析等合并区内部边
            for r in range(ds, ds + n):
                for c in range(2, 13):
                    b = ws_h.cell(r, c).border
                    for s in (b.top, b.bottom, b.left, b.right):
                        thin(s, f"k={k} r={r} c={c} inner")
                blue(ws_h.cell(r, 1).border.left, f"k={k} r={r} left")
                blue(ws_h.cell(r, 13).border.right, f"k={k} r={r} right")
            # 标题行上边与页脚行下边为蓝色外框
            blue(ws_h.cell(r0, 1).border.top, f"k={k} title top")
            blue(ws_h.cell(r0, 1).border.left, f"k={k} title left")
            blue(ws_h.cell(r0, 1).border.right, f"k={k} title right")
            for r in range(r0, rl + 1):
                # 每行最左单元格（合并行取锚点）的左边框为蓝色
                anchor = None
                for mr in ws_h.merged_cells.ranges:
                    if mr.min_row <= r <= mr.max_row and mr.min_col == 1:
                        anchor = ws_h.cell(mr.min_row, mr.min_col)
                        break
                if anchor is None:
                    anchor = ws_h.cell(r, 1)
                blue(anchor.border.left, f"k={k} r={r} outer left edge")
                # 每行最右单元格（合并行取包含 M 列的合并锚点）的右边框为蓝色
                anchor = None
                for mr in ws_h.merged_cells.ranges:
                    if mr.min_row <= r <= mr.max_row and mr.max_col == 13:
                        anchor = ws_h.cell(mr.min_row, mr.min_col)
                        break
                if anchor is None:
                    anchor = ws_h.cell(r, 13)
                blue(anchor.border.right, f"k={k} r={r} outer right edge")

        # --- 竖向报表同样处理
        vb = find_blocks(ws_v, "竖向位移监测数据报表", 5)
        self.assertEqual(len(vb), 4)
        for r0, k, ds, pts in vb:
            n = len(pts)
            rs = ds + n
            rl = rs + 2
            a2 = ws_v.cell(r0 + 1, 1)
            thin(a2.border.top, f"v k={k} 第X次 top")
            thin(a2.border.bottom, f"v k={k} 第X次 bottom")
            blue(a2.border.left, f"v k={k} 第X次 left")
            blue(a2.border.right, f"v k={k} 第X次 right")
            a3 = ws_v.cell(r0 + 2, 1)
            self.assertIn("项目名称：", a3.value)
            thin(a3.border.top, f"v k={k} 项目 top")
            thin(a3.border.bottom, f"v k={k} 项目 bottom")
            thin(a3.border.right, f"v k={k} 项目 right")
            blue(a3.border.left, f"v k={k} 项目 left")
            f3 = ws_v.cell(r0 + 2, 6)
            self.assertIn("天气：", f3.value)
            thin(f3.border.top, f"v k={k} 天气 top")
            thin(f3.border.bottom, f"v k={k} 天气 bottom")
            thin(f3.border.left, f"v k={k} 天气 left")
            blue(f3.border.right, f"v k={k} 天气 right")
            a4 = ws_v.cell(r0 + 3, 1)
            self.assertIn("观测：", a4.value)
            thin(a4.border.top, f"v k={k} 观测 top")
            thin(a4.border.bottom, f"v k={k} 观测 bottom")
            thin(a4.border.right, f"v k={k} 观测 right")
            blue(a4.border.left, f"v k={k} 观测 left")
            f4 = ws_v.cell(r0 + 3, 6)
            self.assertIn("观测日期：", f4.value)
            thin(f4.border.top, f"v k={k} 日期 top")
            thin(f4.border.bottom, f"v k={k} 日期 bottom")
            thin(f4.border.left, f"v k={k} 日期 left")
            blue(f4.border.right, f"v k={k} 日期 right")
            fl = ws_v.cell(rl, 1)
            self.assertEqual(fl.value, "监测负责人：")
            thin(fl.border.top, f"v k={k} 负责人 top")
            thin(fl.border.right, f"v k={k} 负责人 right")
            blue(fl.border.left, f"v k={k} 负责人 left")
            blue(fl.border.bottom, f"v k={k} 负责人 bottom")
            fr = ws_v.cell(rl, 4)
            self.assertTrue(str(fr.value).startswith("监测单位："))
            thin(fr.border.top, f"v k={k} 单位 top")
            thin(fr.border.left, f"v k={k} 单位 left")
            blue(fr.border.right, f"v k={k} 单位 right")
            blue(fr.border.bottom, f"v k={k} 单位 bottom")
            for r in range(ds, ds + n):
                for c in range(2, 7):
                    b = ws_v.cell(r, c).border
                    for s in (b.top, b.bottom, b.left, b.right):
                        thin(s, f"v k={k} r={r} c={c} inner")
                blue(ws_v.cell(r, 1).border.left, f"v k={k} r={r} left")
                blue(ws_v.cell(r, 7).border.right, f"v k={k} r={r} right")
            blue(ws_v.cell(r0, 1).border.top, f"v k={k} title top")
            blue(ws_v.cell(r0, 1).border.left, f"v k={k} title left")
            blue(ws_v.cell(r0, 1).border.right, f"v k={k} title right")
            for r in range(r0, rl + 1):
                anchor = None
                for mr in ws_v.merged_cells.ranges:
                    if mr.min_row <= r <= mr.max_row and mr.min_col == 1:
                        anchor = ws_v.cell(mr.min_row, mr.min_col)
                        break
                if anchor is None:
                    anchor = ws_v.cell(r, 1)
                blue(anchor.border.left, f"v k={k} r={r} outer left edge")
                anchor = None
                for mr in ws_v.merged_cells.ranges:
                    if mr.min_row <= r <= mr.max_row and mr.max_col == 7:
                        anchor = ws_v.cell(mr.min_row, mr.min_col)
                        break
                if anchor is None:
                    anchor = ws_v.cell(r, 7)
                blue(anchor.border.right, f"v k={k} r={r} outer right edge")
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

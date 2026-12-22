# -*- coding: utf-8 -*-
"""监测报表 Excel 输出。

输出一个 xlsx，包含两个工作表：
  * 水平位移监测报表（A4 横向）
  * 竖向位移监测报表（A4 纵向）

排版复刻模板：每期观测独立成表并分页；每期均打印初始值、本次/上次监测值、
本次位移量、累计位移量、换算至主滑方向（水平）/平均变化速率，以及数据分析结论。
单元格直接写入计算后的数值（不依赖外部数据表，打开即可查看/打印）。
"""
from __future__ import annotations

import datetime as _dt
import math
import os
from typing import Callable, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.properties import PageSetupProperties

from .calculator import Block, CalcEngine, HResult, VResult
from .db import ProjectDB

# ---------------------------------------------------------------- styles
THIN = Side(style="thin", color="000000")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
NO_BORDER = Border()
FONT_TITLE = Font(name="黑体", size=14)
FONT10 = Font(name="宋体", size=10)
FONT11 = Font(name="宋体", size=11)

ALIGN_C = Alignment(horizontal="center", vertical="center")
ALIGN_C_WRAP = Alignment(horizontal="center", vertical="center", wrap_text=True)
ALIGN_L = Alignment(horizontal="left", vertical="center")
ALIGN_L_WRAP = Alignment(horizontal="left", vertical="center", wrap_text=True)
ALIGN_R = Alignment(horizontal="right", vertical="center")

FMT_COORD = "0.0000_ "
FMT_DISP = "0.0_ "
FMT_RATE = "0.00_ "
FMT_DATE = '"观测日期："yyyy"年"m"月"d"日"'

# 每期报表外边框：Excel“粗外侧框线”（thick），蓝色，便于在长报表中区分各期
OUTER_BLUE = Side(style="thick", color="2E75B6")

_UNSET = object()


def _set_cell(ws, r: int, c: int, value=_UNSET, font=FONT10, align=ALIGN_C,
              border=BORDER, numfmt: Optional[str] = None):
    cell = ws.cell(r, c)
    if value is not _UNSET:
        cell.value = value
    cell.font = font
    cell.alignment = align
    cell.border = border
    if numfmt:
        cell.number_format = numfmt
    return cell


def _fill_range(ws, r1: int, c1: int, r2: int, c2: int, value=_UNSET,
                font=FONT10, align=ALIGN_C, border=BORDER, numfmt: Optional[str] = None,
                merge: bool = True):
    if merge and (r1 != r2 or c1 != c2):
        ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            v = value if (r == r1 and c == c1) else _UNSET
            _set_cell(ws, r, c, v, font=font, align=align, border=border, numfmt=numfmt)


def _date_text(iso: Optional[str]) -> str:
    if not iso:
        return "观测日期：—"
    try:
        d = _dt.date.fromisoformat(iso[:10])
        return f"观测日期：{d.year}年{d.month}月{d.day}日"
    except Exception:
        return f"观测日期：{iso}"


def _rows_for_text(text: str, chars_per_line: int, line_pt: float = 14.0,
                   min_total: float = 60.0, pad: float = 10.0) -> float:
    if not text:
        return min_total
    lines = 0
    for seg in str(text).split("\n"):
        n = len(seg)
        lines += max(1, math.ceil(n / max(1, chars_per_line)))
    return max(min_total, lines * line_pt + pad)


def _apply_outer_border(ws, r1: int, c1: int, r2: int, c2: int, side: Side = OUTER_BLUE):
    """为一期报表的外围加蓝色外边框，保留原有黑色内部细边框。

    合并单元格的边框保存在合并区域左上角（锚点）单元格上，因此外围边需写到
    目标位置所属合并区域的锚点；否则给 MergedCell 设置的外框会在保存时丢失。
    """
    ranges = list(ws.merged_cells.ranges)

    def resolve(r: int, c: int):
        for mr in ranges:
            if mr.min_row <= r <= mr.max_row and mr.min_col <= c <= mr.max_col:
                return ws.cell(mr.min_row, mr.min_col)
        return ws.cell(r, c)

    def update(cell, **sides):
        b = cell.border if cell.border is not None else Border()
        cell.border = Border(
            left=sides.get("left", b.left),
            right=sides.get("right", b.right),
            top=sides.get("top", b.top),
            bottom=sides.get("bottom", b.bottom),
            diagonal=b.diagonal,
            diagonalUp=b.diagonalUp,
            diagonalDown=b.diagonalDown,
        )

    for c in range(c1, c2 + 1):
        update(resolve(r1, c), top=side)
        update(resolve(r2, c), bottom=side)
    for r in range(r1, r2 + 1):
        update(resolve(r, c1), left=side)
        update(resolve(r, c2), right=side)


# ---------------------------------------------------------------- horizontal
H_HEADERS = ["点号", "坐标X", "坐标Y", "坐标X", "坐标Y", "坐标X", "坐标Y",
             "坐标X1", "坐标Y1", "坐标X2", "坐标Y2", "位移量（mm）", "平均变化速率（mm/d）"]
H_WIDTHS = {"A": 4.87, "B": 15.0, "C": 13.87, "D": 15.0, "E": 13.87, "F": 15.0,
            "G": 13.87, "H": 7.5, "I": 8.62, "J": 9.5, "K": 9.5, "L": 10.62, "M": 10.62}


def _write_horizontal_block(ws, r0: int, block: Block, meta: Dict[str, str]) -> int:
    k = block.round_no
    # 1) 标题
    _fill_range(ws, r0, 1, r0, 13, "水平位移监测数据报表", font=FONT_TITLE, align=ALIGN_C,
                border=NO_BORDER)
    ws.row_dimensions[r0].height = 24.95
    # 2) 第 k 次
    _fill_range(ws, r0 + 1, 1, r0 + 1, 13, k, font=FONT11, align=ALIGN_C,
                border=BORDER, numfmt='"第"General"次"')
    ws.row_dimensions[r0 + 1].height = 15.0
    # 3) 项目名称 / 天气
    _fill_range(ws, r0 + 2, 1, r0 + 2, 7, f"项目名称：{meta.get('name', '')}",
                align=ALIGN_L, border=BORDER)
    _fill_range(ws, r0 + 2, 8, r0 + 2, 13, f"天气：{meta.get('weather', '')}",
                align=ALIGN_R, border=BORDER)
    ws.row_dimensions[r0 + 2].height = 15.0
    # 4) 观测 / 计算 / 校核 + 观测日期
    obs_line = (f"观测：{meta.get('observer', '')}        "
                f"计算：{meta.get('calculator', '')}        "
                f"校核：{meta.get('checker', '')}")
    _fill_range(ws, r0 + 3, 1, r0 + 3, 7, obs_line, align=ALIGN_L, border=BORDER)
    date_str = _date_text(block.date)
    _fill_range(ws, r0 + 3, 8, r0 + 3, 13, date_str, align=ALIGN_R, border=BORDER)
    ws.row_dimensions[r0 + 3].height = 15.0
    # 5) 分组标题
    _set_cell(ws, r0 + 4, 1, None)
    _fill_range(ws, r0 + 4, 2, r0 + 4, 7, "水平位移监测数据", align=ALIGN_C)
    _fill_range(ws, r0 + 4, 8, r0 + 4, 13, "数据分析", align=ALIGN_C)
    ws.row_dimensions[r0 + 4].height = 15.0
    # 6) 二级表头
    _set_cell(ws, r0 + 5, 1, None)
    _fill_range(ws, r0 + 5, 2, r0 + 5, 3, "初始值")
    _fill_range(ws, r0 + 5, 4, r0 + 5, 5, "本次监测值")
    _fill_range(ws, r0 + 5, 6, r0 + 5, 7, "上次监测值")
    _fill_range(ws, r0 + 5, 8, r0 + 5, 9, "本次位移量（mm）")
    _fill_range(ws, r0 + 5, 10, r0 + 5, 11, "累计位移量（mm）")
    _fill_range(ws, r0 + 5, 12, r0 + 5, 13, "换算至主滑方向")
    ws.row_dimensions[r0 + 5].height = 15.0
    # 7) 列标题
    for ci, text in enumerate(H_HEADERS, start=1):
        _set_cell(ws, r0 + 6, ci, text,
                  align=ALIGN_C_WRAP if ci >= 12 else ALIGN_C)
    ws.row_dimensions[r0 + 6].height = 27.95
    # 8) 数据行
    data_start = r0 + 7
    for i, res in enumerate(block.results):
        r = data_start + i
        for c in range(1, 14):
            fmt = FMT_COORD if c <= 7 else (FMT_RATE if c == 13 else FMT_DISP)
            _set_cell(ws, r, c, None, numfmt=fmt)
        ws.cell(r, 1).value = res.point
        ws.row_dimensions[r].height = 15.0
        if res.status == "missing":
            continue
        ws.cell(r, 2).value = res.init_x
        ws.cell(r, 3).value = res.init_y
        if res.status == "new":
            # 新增点首次监测期：仅打印初始值
            continue
        ws.cell(r, 4).value = res.cur_x
        ws.cell(r, 5).value = res.cur_y
        ws.cell(r, 6).value = res.prev_x
        ws.cell(r, 7).value = res.prev_y
        ws.cell(r, 8).value = res.inc_x
        ws.cell(r, 9).value = res.inc_y
        ws.cell(r, 10).value = res.cum_x
        ws.cell(r, 11).value = res.cum_y
        ws.cell(r, 12).value = res.proj
        ws.cell(r, 13).value = res.rate
    # 9) 说明 + 数据分析（跨两行）
    n = len(block.results)
    rs = data_start + n
    need_note = _rows_for_text(block.note_text, chars_per_line=50, min_total=64.2)
    need_ana = _rows_for_text(block.analysis_text, chars_per_line=52, min_total=64.2)
    hh = max(32.1, max(need_note, need_ana) / 2.0)
    _fill_range(ws, rs, 1, rs + 1, 1, "说明", align=ALIGN_C)
    _fill_range(ws, rs, 2, rs + 1, 6, block.note_text, align=ALIGN_L_WRAP)
    _fill_range(ws, rs, 7, rs + 1, 7, "数据分析", align=ALIGN_C)
    _fill_range(ws, rs, 8, rs + 1, 13, block.analysis_text, align=ALIGN_L_WRAP)
    ws.row_dimensions[rs].height = hh
    ws.row_dimensions[rs + 1].height = hh
    # 10) 负责人 / 单位
    rl = rs + 2
    _fill_range(ws, rl, 1, rl, 6, f"监测负责人：{meta.get('leader', '')}",
                align=ALIGN_L, border=BORDER)
    _fill_range(ws, rl, 7, rl, 13, f"监测单位：{meta.get('unit', '')}",
                align=ALIGN_R, border=BORDER)
    ws.row_dimensions[rl].height = 30.0
    _apply_outer_border(ws, r0, 1, rl, 13)
    return rl + 1


# ---------------------------------------------------------------- vertical
V_HEADERS = ["点号", "初始值", "本次监测值", "上次监测值",
             "本次位移量（mm）", "累计位移量（mm）", "平均变化速率（mm/d）"]
V_WIDTHS = {"A": 11.62, "B": 13.62, "C": 10.5, "D": 10.5,
            "E": 12.2, "F": 12.2, "G": 12.6}


def _write_vertical_block(ws, r0: int, block: Block, meta: Dict[str, str]) -> int:
    k = block.round_no
    _fill_range(ws, r0, 1, r0, 7, "竖向位移监测数据报表", font=FONT_TITLE, align=ALIGN_C,
                border=NO_BORDER)
    ws.row_dimensions[r0].height = 39.95
    _fill_range(ws, r0 + 1, 1, r0 + 1, 7, k, font=FONT10, align=ALIGN_C,
                border=BORDER, numfmt='"第"General"次"')
    ws.row_dimensions[r0 + 1].height = 24.95
    _fill_range(ws, r0 + 2, 1, r0 + 2, 5, f"项目名称：{meta.get('name', '')}",
                align=ALIGN_L, border=BORDER)
    _fill_range(ws, r0 + 2, 6, r0 + 2, 7, f"天气：{meta.get('weather', '')}",
                align=ALIGN_R, border=BORDER)
    ws.row_dimensions[r0 + 2].height = 24.95
    obs_line = (f"观测：{meta.get('observer', '')}        "
                f"记录：{meta.get('recorder', '')}        "
                f"校核：{meta.get('checker', '')}")
    _fill_range(ws, r0 + 3, 1, r0 + 3, 5, obs_line, align=ALIGN_L, border=BORDER)
    _fill_range(ws, r0 + 3, 6, r0 + 3, 7, _date_text(block.date),
                align=ALIGN_R, border=BORDER)
    ws.row_dimensions[r0 + 3].height = 24.95
    for ci, text in enumerate(V_HEADERS, start=1):
        _set_cell(ws, r0 + 4, ci, text,
                  align=ALIGN_C_WRAP if ci >= 5 else ALIGN_C)
    ws.row_dimensions[r0 + 4].height = 30.0
    data_start = r0 + 5
    for i, res in enumerate(block.results):
        r = data_start + i
        for c in range(1, 8):
            fmt = FMT_COORD if c <= 4 else (FMT_RATE if c == 7 else FMT_DISP)
            _set_cell(ws, r, c, None, numfmt=fmt)
        ws.cell(r, 1).value = res.point
        if res.status == "missing":
            continue
        ws.cell(r, 2).value = res.init_h
        if res.status == "new":
            continue
        ws.cell(r, 3).value = res.cur_h
        ws.cell(r, 4).value = res.prev_h
        ws.cell(r, 5).value = res.inc_h
        ws.cell(r, 6).value = res.cum_h
        ws.cell(r, 7).value = res.rate
    n = len(block.results)
    rs = data_start + n
    need_note = _rows_for_text(block.note_text, chars_per_line=17, min_total=60.0)
    need_ana = _rows_for_text(block.analysis_text, chars_per_line=25, min_total=60.0)
    hh = max(30.0, max(need_note, need_ana) / 2.0)
    _fill_range(ws, rs, 1, rs + 1, 1, "说明", align=ALIGN_C)
    _fill_range(ws, rs, 2, rs + 1, 3, block.note_text, align=ALIGN_L_WRAP)
    _fill_range(ws, rs, 4, rs + 1, 4, "数据分析", align=ALIGN_C)
    _fill_range(ws, rs, 5, rs + 1, 7, block.analysis_text, align=ALIGN_L_WRAP)
    ws.row_dimensions[rs].height = hh
    ws.row_dimensions[rs + 1].height = hh
    rl = rs + 2
    _fill_range(ws, rl, 1, rl, 3, f"监测负责人：{meta.get('leader', '')}",
                align=ALIGN_L, border=BORDER)
    _fill_range(ws, rl, 4, rl, 7, f"监测单位：{meta.get('unit', '')}",
                align=ALIGN_R, border=BORDER)
    ws.row_dimensions[rl].height = 35.1
    _apply_outer_border(ws, r0, 1, rl, 7)
    return rl + 1


def _setup_sheet(ws, orientation: str, widths: Dict[str, float], last_row: int, last_col: int):
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = orientation
    ws.page_setup.paperSize = 9  # A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=False)
    ws.page_setup.scale = 80
    ws.page_margins.left = 0.7
    ws.page_margins.right = 0.7
    ws.page_margins.top = 0.75
    ws.page_margins.bottom = 0.75
    ws.page_margins.header = 0.3
    ws.page_margins.footer = 0.3
    ws.print_area = f"A1:{get_column_letter(last_col)}{max(1, last_row)}"


def _empty_sheet_message(ws, title: str, max_col: int):
    _fill_range(ws, 1, 1, 1, max_col, title, font=FONT_TITLE, align=ALIGN_C, border=NO_BORDER)
    ws.row_dimensions[1].height = 30
    _fill_range(ws, 3, 1, 3, max_col, "所选范围内无该类型监测数据。", align=ALIGN_C,
                border=NO_BORDER)
    ws.row_dimensions[3].height = 24


def generate_report(db: ProjectDB, output_path: str, start_round: int, end_round: int,
                    progress_cb: Optional[Callable[[int, int], None]] = None) -> Dict:
    """生成监测报表 xlsx，返回统计信息字典。"""
    engine = CalcEngine(db)
    meta = db.get_meta()
    h_rounds = [k for k in engine.h_rounds if start_round <= k <= end_round]
    v_rounds = [k for k in engine.v_rounds if start_round <= k <= end_round]
    total = len(h_rounds) + len(v_rounds)
    done = 0

    wb = Workbook()
    ws_h = wb.active
    ws_h.title = "水平位移监测报表"
    ws_v = wb.create_sheet("竖向位移监测报表")

    # ---- horizontal sheet
    if h_rounds:
        r = 1
        block_ends: List[int] = []
        for k in h_rounds:
            block = engine.h_block(k)
            if block is None:
                continue
            r = _write_horizontal_block(ws_h, r, block, meta)
            block_ends.append(r - 1)
            done += 1
            if progress_cb:
                progress_cb(done, total)
        for end_row in block_ends[:-1]:
            ws_h.row_breaks.append(Break(id=end_row))
        _setup_sheet(ws_h, "landscape", H_WIDTHS, block_ends[-1] if block_ends else 1, 13)
    else:
        _empty_sheet_message(ws_h, "水平位移监测数据报表", 13)
        _setup_sheet(ws_h, "landscape", H_WIDTHS, 3, 13)

    # ---- vertical sheet
    if v_rounds:
        r = 1
        block_ends = []
        for k in v_rounds:
            block = engine.v_block(k)
            if block is None:
                continue
            r = _write_vertical_block(ws_v, r, block, meta)
            block_ends.append(r - 1)
            done += 1
            if progress_cb:
                progress_cb(done, total)
        for end_row in block_ends[:-1]:
            ws_v.row_breaks.append(Break(id=end_row))
        _setup_sheet(ws_v, "portrait", V_WIDTHS, block_ends[-1] if block_ends else 1, 7)
    else:
        _empty_sheet_message(ws_v, "竖向位移监测数据报表", 7)
        _setup_sheet(ws_v, "portrait", V_WIDTHS, 3, 7)

    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    tmp_path = output_path + ".tmp"
    try:
        wb.save(tmp_path)
        os.replace(tmp_path, output_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
    first_round = min(h_rounds + v_rounds) if (h_rounds or v_rounds) else None
    last_round = max(h_rounds + v_rounds) if (h_rounds or v_rounds) else None
    return {
        "path": os.path.abspath(output_path),
        "h_blocks": len(h_rounds),
        "v_blocks": len(v_rounds),
        "first_round": first_round,
        "last_round": last_round,
    }

# -*- coding: utf-8 -*-
"""生成与模板同结构的数值示例数据（84 期、26 点、含新增点与 JC6 缺失），用于演示/测试。"""
import datetime as dt
import math
import os
import random
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side


def build(path):
    rng = random.Random(20251111)
    points = [f"JC{i}" for i in range(1, 27)]
    starts = {}
    for p in points[:16]:
        starts[p] = 1
    for p in ("JC17", "JC18", "JC19", "JC20"):
        starts[p] = 12
    starts["JC21"] = 14
    for p in ("JC22", "JC23"):
        starts[p] = 25
    for p in ("JC24", "JC25"):
        starts[p] = 31
    starts["JC26"] = 47
    n_obs = 84
    missing = {("JC6", k) for k in (10, 11, 12, 13)}
    start_date = dt.date(2025, 11, 11)

    # 各点基础坐标与速率（mm/d）
    base = {}
    for i, p in enumerate(points):
        bx = 3518400.0 + i * 13.7 + rng.uniform(-1.0, 1.0)
        by = 408150.0 + i * 6.3 + rng.uniform(-1.0, 1.0)
        bh = 521.0 + i * 1.35 + rng.uniform(-0.2, 0.2)
        k = i + 1
        vx = -1.15 - 0.018 * k + rng.uniform(-0.08, 0.08)      # mm/d
        vy = -1.62 - 0.015 * k + rng.uniform(-0.10, 0.10)
        vh = -0.32 - 0.012 * k + rng.uniform(-0.03, 0.03)      # mm/d 沉降为负
        base[p] = (bx, by, bh, vx, vy, vh)

    wb = Workbook()
    ws_h = wb.active
    ws_h.title = "水平位移监测数据"
    ws_v = wb.create_sheet("竖向位移监测数据")

    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center")
    font = Font(name="宋体", size=10)

    # ---------------- 水平位移监测数据：行1 观测时间；行2 期次；行3 X/Y；数据自第4行
    ws_h.cell(1, 1, "观测时间")
    ws_h.cell(2, 1, "点号")
    ws_h.cell(3, 1, None)
    for k in range(1, n_obs + 1):
        c = 2 * k
        if k == 1:
            ws_h.cell(1, c, start_date)
        else:
            prev = c - 2
            ws_h.cell(1, c, f"={ws_h.cell(1, prev).coordinate}+1")
        ws_h.cell(2, c, "初始值" if k == 1 else f"第{k}次")
        ws_h.cell(3, c, "X")
        ws_h.cell(3, c + 1, "Y")
    for r, p in enumerate(points, start=4):
        ws_h.cell(r, 1, p)
        bx, by, bh, vx, vy, vh = base[p]
        first = starts[p]
        for k in range(first, n_obs + 1):
            if (p, k) in missing:
                continue
            if k == first:
                x = round(bx, 4)
                y = round(by, 4)
            else:
                days = (k - first)
                x = round(bx + (vx * days) / 1000.0 + rng.uniform(-0.0006, 0.0006), 4)
                y = round(by + (vy * days) / 1000.0 + rng.uniform(-0.0006, 0.0006), 4)
            ws_h.cell(r, 2 * k, f"{x:.4f}")
            ws_h.cell(r, 2 * k + 1, f"{y:.4f}")

    # ---------------- 竖向位移监测数据：行1 表头；数据自第2行
    ws_v.cell(1, 1, "点名")
    ws_v.cell(1, 2, "初始值")
    for k in range(2, n_obs + 1):
        ws_v.cell(1, k + 1, f"观测值{k}")
    for r, p in enumerate(points, start=2):
        ws_v.cell(r, 1, p)
        bx, by, bh, vx, vy, vh = base[p]
        first = starts[p]
        for k in range(first, n_obs + 1):
            if (p, k) in missing:
                continue
            if k == first:
                h = round(bh, 4)
            else:
                days = (k - first)
                h = round(bh + (vh * days) / 1000.0 + rng.uniform(-0.0004, 0.0004), 4)
            ws_v.cell(r, k + 1, f"{h:.4f}")

    for ws in (ws_h, ws_v):
        for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=ws.max_column):
            for c in row:
                if c.value is not None:
                    c.font = font
                    c.alignment = center
                    c.border = border
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    wb.save(path)
    print("saved", path, "h_cols", ws_h.max_column, "v_cols", ws_v.max_column)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "示例监测数据.xlsx")
    build(out)

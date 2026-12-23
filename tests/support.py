# -*- coding: utf-8 -*-
"""测试辅助：构造小型工程数据。"""
from __future__ import annotations

import os

from core.db import ProjectDB
from core.importer import ParsedWorkbook


def make_parsed(h, v, dates, h_max_obs=None, v_max_obs=None) -> ParsedWorkbook:
    p = ParsedWorkbook()
    p.h = h
    p.v = v
    p.dates = dict(dates)
    p.h_max_obs = h_max_obs if h_max_obs is not None else max((max(m) for m in h.values() if m), default=0)
    p.v_max_obs = v_max_obs if v_max_obs is not None else max((max(m) for m in v.values() if m), default=0)
    p.h_min_obs = min((min(m) for m in h.values() if m), default=0)
    p.v_min_obs = min((min(m) for m in v.values() if m), default=0)
    p.h_present_points = list(h.keys())
    p.v_present_points = list(v.keys())
    return p


def make_project(tmpdir: str, h, v, dates, policy: str = "carry", name: str = "测试工程",
                 main_slide_angle: str = "235") -> ProjectDB:
    db = ProjectDB.create(os.path.join(tmpdir, name + ".db"), name)
    if main_slide_angle is not None:
        db.set_meta({"main_slide_angle": main_slide_angle})
    db.replace_all(make_parsed(h, v, dates), policy=policy)
    return db


def base_dataset():
    """4 期、3 个点（JC3 自第 3 期起新增；JC2 第 2 期水平缺失、第 3 期竖向缺失）。"""
    dates = {1: "2025-01-01", 2: "2025-01-03", 3: "2025-01-06", 4: "2025-01-10"}
    h = {
        "JC1": {
            1: (100.000, 200.000),
            2: (100.002, 200.001),
            3: (100.004, 200.002),
            4: (100.006, 200.003),
        },
        "JC2": {
            1: (100.000, 200.000),
            3: (100.010, 200.010),
            4: (100.012, 200.020),
        },
        "JC3": {
            3: (100.100, 200.100),
            4: (100.103, 200.101),
        },
    }
    v = {
        "JC1": {1: 50.000, 2: 49.998, 3: 49.997, 4: 49.995},
        "JC2": {1: 40.000, 2: 39.990, 4: 39.980},
        "JC3": {3: 30.000, 4: 30.004},
    }
    return h, v, dates

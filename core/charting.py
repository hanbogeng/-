# -*- coding: utf-8 -*-
"""变化曲线图的数据准备（与界面绘制分离，便于测试）。

数据来源：
  * 水平位移：计算核对中的“换算至主滑方向位移（mm）”（主滑方向未设置时不可绘制）；
  * 竖向位移：计算核对中的“累计位移量（mm）”。
横轴为观测日期（YYYY/MM/DD），纵轴为位移量（mm）：纵轴范围与刻度间隔均按绘图数据
自适应（刻度间隔为 10 的倍数，刻度必含 0）。水平位移曲线下限必须小于 0 且为 10 的
倍数，0 以下至少保留一个负刻度；竖向位移曲线上限必须大于 0 且为 10 的倍数，
0 以上至少保留一个正刻度。
"""
from __future__ import annotations

import colorsys
import datetime as _dt
import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .calculator import CalcEngine
from .validators import point_seq

DEFAULT_TITLES = {
    "H": "水平位移变化曲线图",
    "V": "竖向位移变化曲线图",
}
Y_TICK_UNIT = 10.0  # 纵轴刻度间隔与边界均为 10 的倍数
NO_ANGLE_MESSAGE = (
    "尚未设置主滑方向，无法计算水平位移的换算至主滑方向位移量和平均变化速率。\n"
    "请点击窗口顶部“工程设置”，填写主滑方向角度 α 后查看水平位移变化曲线图。"
)
NO_SELECTION_MESSAGE = "请在左侧勾选至少一个监测点以绘制变化曲线图。"
NO_DATA_MESSAGE = "所选监测点没有可绘制的位移数据（或缺少观测日期）。"

# 和谐且易区分的配色（前 10 个为主色，后续为扩展色）
PALETTE: List[str] = [
    "#1F77B4", "#D62728", "#2CA02C", "#FF7F0E", "#9467BD",
    "#17BECF", "#E377C2", "#8C564B", "#BCBD22", "#4E79A7",
    "#F28E2B", "#E15759", "#76B7B2", "#59A14F", "#EDC948",
    "#B07AA1", "#FF9DA7", "#9C755F", "#7F7F7F", "#1B9E77",
    "#D95F02", "#7570B3", "#E7298A", "#66A61E", "#A6761D",
    "#666666", "#3B5998", "#C0392B", "#16A085", "#8E44AD",
    "#2C3E50", "#B8860B", "#008B8B", "#A0522D", "#6A5ACD",
    "#2E8B57",
]
MARKER_SHAPES = 20  # 渲染层可用的基础点样数量（实心/空心组合可支持更多点）


@dataclass
class ChartPoint:
    date: _dt.date
    value: float
    round_no: int = 0
    rate: Optional[float] = None


@dataclass
class ChartSeries:
    point: str
    color: str
    marker_index: int
    points: List[ChartPoint] = field(default_factory=list)

    @property
    def marker_shape(self) -> int:
        return marker_style(self.marker_index)[0]

    @property
    def marker_hollow(self) -> bool:
        return marker_style(self.marker_index)[1]


@dataclass
class TimeTick:
    day_offset: int
    date: _dt.date
    label: str  # YYYY/MM/DD


@dataclass
class ChartData:
    kind: str
    title: str
    series: List[ChartSeries] = field(default_factory=list)
    start_date: Optional[_dt.date] = None
    end_date: Optional[_dt.date] = None
    total_days: int = 0
    y_lower: float = -Y_TICK_UNIT
    y_upper: float = Y_TICK_UNIT
    y_step: float = Y_TICK_UNIT
    y_ticks: List[float] = field(default_factory=list)
    x_ticks: List[TimeTick] = field(default_factory=list)
    error: str = ""

    @property
    def has_data(self) -> bool:
        return not self.error and bool(self.series)

    def value_span(self) -> float:
        return max(1e-9, self.y_upper - self.y_lower)


def marker_style(index: int) -> Tuple[int, bool]:
    """返回 (基础点样序号, 是否空心)。同一图中不同曲线组合均不重复。"""
    shape = int(index) % MARKER_SHAPES
    hollow = ((int(index) // MARKER_SHAPES) % 2) == 1
    return shape, hollow


def palette_color(index: int) -> str:
    if index < len(PALETTE):
        return PALETTE[index]
    h = ((index * 137.508) % 360.0) / 360.0
    r, g, b = colorsys.hsv_to_rgb(h, 0.62, 0.72)
    return "#{:02X}{:02X}{:02X}".format(int(r * 255), int(g * 255), int(b * 255))


def _parse_date(value: Optional[str]) -> Optional[_dt.date]:
    if not value:
        return None
    try:
        return _dt.date.fromisoformat(str(value)[:10])
    except Exception:
        return None


def nice_step(raw: float) -> float:
    """为分度值选择 1/2/5 × 10^n 的整齐步长。"""
    if raw is None or not math.isfinite(raw) or raw <= 0:
        return 1.0
    exp = math.floor(math.log10(raw))
    frac = raw / (10.0 ** exp)
    if frac <= 1.0:
        m = 1.0
    elif frac <= 2.0:
        m = 2.0
    elif frac <= 5.0:
        m = 5.0
    else:
        m = 10.0
    return m * (10.0 ** exp)


def _y_axis_step(max_abs: float, target_intervals: int = 8) -> float:
    """按最大幅值选择纵轴刻度间隔：始终为 10 的倍数，最小 10，幅值越大间隔越大。"""
    raw = max(0.0, float(max_abs)) / max(1, int(target_intervals))
    if raw <= Y_TICK_UNIT:
        return Y_TICK_UNIT
    exp = math.floor(math.log10(raw))
    base = 10.0 ** exp
    frac = raw / base
    step = 10.0 * base
    for m in (1.0, 2.0, 3.0, 5.0, 10.0):
        if frac <= m + 1e-12:
            step = m * base
            break
    step = max(Y_TICK_UNIT, math.ceil(step / Y_TICK_UNIT) * Y_TICK_UNIT)
    return float(step)


def compute_y_axis(values: Sequence[float], kind: str = "H",
                   target_intervals: int = 8) -> Tuple[float, float, float, List[float]]:
    """按绘图数据自适应纵轴范围与等距刻度。

    * 刻度间隔为 10 的倍数（10、20、30、50、100…），随数据最大幅值自适应：
      幅值越大间隔越大，幅值越小间隔越小（最小 10）。
    * 刻度必含 0，且边界与间隔对齐（均为 10 的倍数）。
    * 水平位移曲线（kind="H"）：下限必须小于 0 且为 10 的倍数，0 以下至少保留
      一个负刻度；上限按数据最大值向上取整（无正数据时可为 0）。
    * 竖向位移曲线（kind="V"）：上限必须大于 0 且为 10 的倍数，0 以上至少保留
      一个正刻度；下限按数据最小值向下取整（无负数据时可为 0）。
    """
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    data_min = min(vals) if vals else 0.0
    data_max = max(vals) if vals else 0.0
    max_abs = max(abs(data_min), abs(data_max), 0.0)
    step = _y_axis_step(max_abs, target_intervals)

    lower = math.floor(min(data_min, 0.0) / step) * step
    upper = math.ceil(max(data_max, 0.0) / step) * step
    if kind == "V":
        # 竖向曲线：上限必须大于 0（0 以上至少一个正刻度）
        if upper <= 0:
            upper = step
    else:
        # 水平曲线：下限必须小于 0（0 以下至少一个负刻度）
        if lower >= 0:
            lower = -step

    lower = round(float(lower), 10)
    upper = round(float(upper), 10)
    n = int(round((upper - lower) / step))
    zero_index = int(round(-lower / step))
    ticks: List[float] = []
    for i in range(n + 1):
        if i == zero_index:
            ticks.append(0.0)
            continue
        v = round(lower + i * step, 10)
        if abs(v) < 1e-9:
            v = 0.0
        ticks.append(v)
    return lower, upper, float(step), ticks


def _nice_day_step(raw: float) -> int:
    candidates = [1, 2, 3, 5, 7, 10, 14, 15, 20, 30, 45, 60, 90, 120,
                  180, 240, 365, 730, 1095, 1825]
    for c in candidates:
        if c >= raw:
            return c
    return int(math.ceil(raw))


def build_time_ticks(start: _dt.date, end: _dt.date, max_ticks: int = 8) -> List[TimeTick]:
    total = (end - start).days
    if total <= 0:
        return [TimeTick(0, start, start.strftime("%Y/%m/%d"))]
    step = _nice_day_step(total / max(1, max_ticks))
    offsets = list(range(0, total + 1, step))
    if offsets[-1] != total:
        if total - offsets[-1] < max(1, step * 0.45):
            offsets[-1] = total
        else:
            offsets.append(total)
    out: List[TimeTick] = []
    for off in offsets:
        d = start + _dt.timedelta(days=off)
        out.append(TimeTick(off, d, d.strftime("%Y/%m/%d")))
    return out


def points_with_series(engine: CalcEngine, kind: str) -> List[str]:
    """返回该类型下具有计算结果序列的点位（按点号顺序）。"""
    out: List[str] = []
    for pt in engine.points:
        series = engine.series_for(kind, pt)
        if series:
            out.append(pt)
    return sorted(out, key=point_seq)


def series_points(engine: CalcEngine, kind: str, point: str) -> List[ChartPoint]:
    """取某点位可绘制的位移序列：水平取换算至主滑方向位移，竖向取累计位移。"""
    series = engine.series_for(kind, point)
    out: List[ChartPoint] = []
    for k in sorted(series):
        res = series[k]
        if getattr(res, "status", "") == "missing":
            continue
        if kind == "H":
            val = getattr(res, "proj", None)
        else:
            val = getattr(res, "cum_h", None)
        if val is None:
            continue
        d = _parse_date(engine.dates.get(k))
        if d is None:
            continue
        out.append(ChartPoint(date=d, value=float(val), round_no=int(k),
                              rate=getattr(res, "rate", None)))
    out.sort(key=lambda p: (p.date, p.round_no))
    return out


def build_chart_data(engine: CalcEngine, kind: str, selected_points: Iterable[str],
                     title: Optional[str] = None) -> ChartData:
    title = (title or "").strip() or DEFAULT_TITLES.get(kind, "变化曲线图")
    data = ChartData(kind=kind, title=title)
    if kind == "H" and engine.main_slide_angle is None:
        data.error = NO_ANGLE_MESSAGE
        return data

    wanted = set(selected_points or [])
    ordered = [p for p in points_with_series(engine, kind) if p in wanted]
    # 也允许传入未在 points 列表但存在数据的点（保持传入顺序）
    if not ordered and wanted:
        ordered = sorted([p for p in wanted if engine.series_for(kind, p)], key=point_seq)
    if not ordered:
        data.error = NO_SELECTION_MESSAGE
        return data

    series_list: List[ChartSeries] = []
    all_points: List[ChartPoint] = []
    for pt in ordered:
        pts = series_points(engine, kind, pt)
        if not pts:
            continue
        idx = len(series_list)
        cs = ChartSeries(point=pt, color=palette_color(idx), marker_index=idx, points=pts)
        series_list.append(cs)
        all_points.extend(pts)

    if not series_list:
        data.error = NO_DATA_MESSAGE
        return data

    data.series = series_list
    start = min(p.date for p in all_points)
    end = max(p.date for p in all_points)
    data.start_date = start
    data.end_date = end
    data.total_days = max(0, (end - start).days)
    values = [p.value for p in all_points]
    # 纵轴范围与刻度按图表类型及数据幅值自适应
    lower, upper, step, ticks = compute_y_axis(values, kind=kind)
    data.y_lower = lower
    data.y_upper = upper
    data.y_step = step
    data.y_ticks = ticks
    data.x_ticks = build_time_ticks(start, end)
    return data


def tick_text(value: float, step: float) -> str:
    """纵轴刻度文字：只写数字，不写单位 mm。"""
    if step >= 1 or abs(step - round(step)) < 1e-9:
        s = f"{value:.0f}"
    else:
        decimals = max(0, int(math.ceil(-math.log10(step) - 1e-9)))
        s = f"{value:.{decimals}f}"
    if s in ("-0", "-0.0"):
        s = "0"
    return s

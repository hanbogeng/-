# -*- coding: utf-8 -*-
"""变化曲线图的数据准备（与界面绘制分离，便于测试）。

数据来源：
  * 水平位移：计算核对中的“换算至主滑方向位移（mm）”（主滑方向未设置时不可绘制）；
  * 竖向位移：计算核对中的“累计位移量（mm）”。
横轴为观测日期（YYYY/MM/DD），纵轴为位移量（mm）：水平位移曲线按最大位移自适应且
最低刻度为 -30；竖向位移曲线竖轴最大值固定为 10，最低刻度同样自 -30 起，
当数据低于 -30 时向下扩展以避免截断曲线。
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
Y_LOWER_DEFAULT = -30.0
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
    y_lower: float = Y_LOWER_DEFAULT
    y_upper: float = 10.0
    y_step: float = 5.0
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


def compute_y_axis(values: Sequence[float], min_lower: float = Y_LOWER_DEFAULT,
                   target_intervals: int = 8,
                   fixed_upper: Optional[float] = None) -> Tuple[float, float, float, List[float]]:
    """按绘制的最大位移量自适应纵轴分度。

    * 最低刻度默认从 -30 开始（不以 0 为最低值）；
    * 若数据低于 -30，则为了完整显示曲线，纵轴向下扩展到包含最小值的整齐刻度；
    * 最大刻度覆盖最大位移量（同时保证包含 0 参考位置）；
    * fixed_upper 不为空时（竖向位移曲线图固定最大值 10），上边界固定为该值，
      下边界仍按 -30 起、在数据更低时向下扩展，刻度等距且最高刻度恰为 fixed_upper。
    """
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    data_min = min(vals) if vals else 0.0
    data_max = max(vals) if vals else 0.0

    if fixed_upper is not None:
        upper = float(fixed_upper)
        if data_min >= min_lower:
            lower = float(min_lower)
            span = max(upper - lower, 1e-9)
            step = nice_step(span / max(1, target_intervals))
            n = int(math.ceil(span / step - 1e-9))
        else:
            needed = upper - data_min
            step = nice_step(max(needed, 1.0) / max(1, target_intervals))
            n = int(math.ceil(needed / step - 1e-9))
            lower = upper - n * step
        # 若 step 不能整除 span，则调整下边界使最高刻度正好等于 fixed_upper
        top = upper
        lower = top - n * step
        ticks: List[float] = []
        for i in range(n + 1):
            v = round(lower + i * step, 10)
            if abs(v) < 1e-9:
                v = 0.0
            ticks.append(v)
        ticks[-1] = round(top, 10)
        return round(lower, 10), round(top, 10), step, ticks

    upper_ref = max(0.0, data_max)

    if data_min < min_lower:
        span = max(upper_ref - data_min, abs(data_min) * 0.25, 1.0)
        step = nice_step(span / max(1, target_intervals))
        lower = math.floor(data_min / step) * step
        # 浮点保护：保证 lower <= data_min 且低于 -30
        if lower > data_min + 1e-9:
            lower -= step
        if lower >= min_lower:
            lower = math.floor((min_lower - step) / step) * step
    else:
        lower = float(min_lower)
        span = max(upper_ref - lower, 1.0)
        step = nice_step(span / max(1, target_intervals))

    top = lower + math.ceil((max(upper_ref, data_max) - lower - 1e-9) / step) * step
    if top <= lower + 1e-9:
        top = lower + step
    n = int(round((top - lower) / step))
    ticks: List[float] = []
    for i in range(n + 1):
        v = round(lower + i * step, 10)
        if abs(v) < 1e-9:
            v = 0.0
        ticks.append(v)
    return round(lower, 10), round(top, 10), step, ticks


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
    # 竖向位移曲线图竖轴最大值固定为 10；水平位移曲线按最大位移自适应
    lower, upper, step, ticks = compute_y_axis(
        values, fixed_upper=10.0 if kind == "V" else None)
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

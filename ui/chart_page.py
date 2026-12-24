# -*- coding: utf-8 -*-
"""变化曲线图页面：按勾选的监测点实时绘制位移-时间曲线，并可导出为图片。"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPen,
    QPolygonF,
)
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from core.charting import (
    DEFAULT_TITLES,
    MARKER_SHAPES,
    NO_ANGLE_MESSAGE,
    ChartData,
    build_chart_data,
    marker_style,
    points_with_series,
    tick_text,
)
from core.validators import point_seq
from ui.dialogs import ChartExportDialog, PointComboManagerDialog
from ui.widgets import AppTabBar, ComboMenuItem

FONT_FAMILY = "Microsoft YaHei UI"
TITLE_COLOR = "#17365d"
TEXT_COLOR = "#1f2937"
MUTED_COLOR = "#6b7280"
GRID_COLOR = "#e8edf3"
AXIS_COLOR = "#475569"

_MARKER_POLYGONS: Optional[List[List[Tuple[float, float]]]] = None


def _regular(n: int, start_deg: float = -90.0, radius: float = 1.0) -> List[Tuple[float, float]]:
    return [
        (radius * math.cos(math.radians(start_deg + i * 360.0 / n)),
         radius * math.sin(math.radians(start_deg + i * 360.0 / n)))
        for i in range(n)
    ]


def _star(points: int, outer: float = 1.18, inner: float = 0.48) -> List[Tuple[float, float]]:
    arr: List[Tuple[float, float]] = []
    for i in range(points * 2):
        r = outer if i % 2 == 0 else inner
        ang = math.radians(-90.0 + i * 180.0 / points)
        arr.append((r * math.cos(ang), r * math.sin(ang)))
    return arr


def _rotate(pts: List[Tuple[float, float]], deg: float) -> List[Tuple[float, float]]:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


def _marker_polygons() -> List[List[Tuple[float, float]]]:
    global _MARKER_POLYGONS
    if _MARKER_POLYGONS is not None:
        return _MARKER_POLYGONS
    plus = [
        (-0.36, -1.0), (0.36, -1.0), (0.36, -0.36), (1.0, -0.36),
        (1.0, 0.36), (0.36, 0.36), (0.36, 1.0), (-0.36, 1.0),
        (-0.36, 0.36), (-1.0, 0.36), (-1.0, -0.36), (-0.36, -0.36),
    ]
    shapes = [
        _regular(24),                                      # 0 圆形
        [(-1, -1), (1, -1), (1, 1), (-1, 1)],              # 1 方形
        [(0, -1.15), (1.02, 0), (0, 1.15), (-1.02, 0)],    # 2 菱形
        [(0, -1.15), (1.02, 0.85), (-1.02, 0.85)],         # 3 上三角
        [(0, 1.15), (1.02, -0.85), (-1.02, -0.85)],        # 4 下三角
        [(-1.15, 0), (0.85, 1.02), (0.85, -1.02)],         # 5 左三角
        [(1.15, 0), (-0.85, 1.02), (-0.85, -1.02)],        # 6 右三角
        _regular(5),                                       # 7 五边形
        _regular(6),                                       # 8 六边形
        _regular(8),                                       # 9 八边形
        _star(5),                                          # 10 五角星
        _star(4),                                          # 11 四角星
        _star(6, inner=0.52),                              # 12 六角星
        [(-0.8, -1), (0.8, -1), (1.1, 0.95), (-1.1, 0.95)], # 13 梯形
        [(-0.55, -1), (1.05, -1), (0.55, 1), (-1.05, 1)],  # 14 平行四边形
        [(-0.5, -1.2), (0.5, -1.2), (0.5, 1.2), (-0.5, 1.2)],  # 15 竖长矩形
        [(0, -1.3), (0.62, 0), (0, 1.3), (-0.62, 0)],      # 16 细菱形
        plus,                                              # 17 十字
        _rotate(plus, 45.0),                               # 18 斜十字
        [(-1, -0.55), (0.15, -0.55), (0.15, -1.0), (1.15, 0),
         (0.15, 1.0), (0.15, 0.55), (-1, 0.55)],           # 19 箭头
    ]
    assert len(shapes) == MARKER_SHAPES
    _MARKER_POLYGONS = shapes
    return shapes


def _draw_marker(p: QPainter, cx: float, cy: float, size: float,
                 shape: int, hollow: bool, color: str):
    pts = _marker_polygons()[shape % MARKER_SHAPES]
    poly = QPolygonF([QPointF(cx + x * size, cy + y * size) for x, y in pts])
    pen = QColor(color)
    p.setPen(pen)
    pen_obj = QPen(pen)
    pen_obj.setWidthF(max(0.8, size * 0.35) if hollow else max(0.6, size * 0.2))
    pen_obj.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen_obj)
    if hollow:
        p.setBrush(QBrush(QColor("#ffffff")))
    else:
        p.setBrush(QBrush(pen))
    p.drawPolygon(poly)


def _fit_font(base_px: float, bold: bool, text: str, max_width: float,
              min_px: float = 9.0) -> QFont:
    px = float(base_px)
    font = QFont(FONT_FAMILY)
    while px >= min_px:
        f = QFont(FONT_FAMILY)
        f.setPixelSize(max(1, int(round(px))))
        f.setBold(bold)
        if QFontMetricsF(f).horizontalAdvance(text) <= max_width:
            return f
        px -= 0.5
    f = QFont(FONT_FAMILY)
    f.setPixelSize(max(1, int(round(min_px))))
    f.setBold(bold)
    return f


def _font(px: float, bold: bool = False) -> QFont:
    f = QFont(FONT_FAMILY)
    f.setPixelSize(max(1, int(round(px))))
    f.setBold(bold)
    return f


def paint_chart(p: QPainter, rect: QRectF, data: Optional[ChartData]):
    """在 rect 区域内绘制整张变化曲线图（界面预览与图片导出共用）。"""
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    ox, oy, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    p.fillRect(rect, QColor("#ffffff"))
    if w <= 20 or h <= 20:
        return
    title = data.title if data is not None else "变化曲线图"
    pad = max(12.0, min(26.0, min(w, h) * 0.028))
    title_px = max(16.0, min(34.0, h * 0.036))
    if w < 520:
        title_px = min(title_px, 21.0)
    title_font = _fit_font(title_px, True, title, w - 2 * pad, min_px=10.0)
    title_fm = QFontMetricsF(title_font)
    title_h = title_fm.height()
    p.setFont(title_font)
    p.setPen(QColor(TITLE_COLOR))
    p.drawText(QRectF(ox + pad, oy + pad, w - 2 * pad, title_h + 2),
               int(Qt.AlignHCenter | Qt.AlignVCenter), title)

    if data is None or data.error or not data.series:
        msg = data.error if data is not None else "暂无可绘制的曲线数据。"
        msg_px = max(11.0, min(19.0, title_px * 0.56))
        f = _font(msg_px)
        fm = QFontMetricsF(f)
        p.setFont(f)
        p.setPen(QColor(MUTED_COLOR))
        lines = str(msg).split("\n") or [""]
        total_h = len(lines) * (fm.height() + 6)
        y = oy + (h + title_h) / 2.0 - total_h / 2.0
        for line in lines:
            lh = fm.height()
            p.drawText(QRectF(ox + pad, y, w - 2 * pad, lh + 2),
                       int(Qt.AlignHCenter | Qt.AlignVCenter), line)
            y += lh + 6
        return

    tick_px = max(10.0, min(16.5, h * 0.016))
    xlabel_px = max(13.0, title_px * 0.80)
    ylabel_px = max(12.0, title_px * 0.68)
    tick_font = _font(tick_px)
    tick_fm = QFontMetricsF(tick_font)
    xlabel_font = _font(xlabel_px, False)
    xlabel_fm = QFontMetricsF(xlabel_font)
    ylabel_font = _font(ylabel_px, False)
    ylabel_fm = QFontMetricsF(ylabel_font)

    y_tick_texts = [tick_text(v, data.y_step) for v in data.y_ticks]
    max_tick_w = max([tick_fm.horizontalAdvance(t) for t in y_tick_texts] + [24.0])
    legend_fm = QFontMetricsF(_font(max(10.0, tick_px)))
    max_name_w = max([legend_fm.horizontalAdvance(s.point) for s in data.series] + [34.0])
    legend_sample_w = max(26.0, tick_px * 2.1)
    legend_w = legend_sample_w + 8.0 + max_name_w
    legend_gap = max(14.0, w * 0.016)

    top = pad + title_h + max(16.0, h * 0.024)
    bottom = pad + xlabel_fm.height() + 10.0 + tick_fm.height() + 10.0
    left = pad + ylabel_fm.height() + 8.0 + max_tick_w + 10.0
    right = legend_gap + legend_w + pad * 0.6
    plot_left = ox + left
    plot_top = oy + top
    plot_right = max(plot_left + 40.0, ox + w - right)
    plot_bottom = max(plot_top + 40.0, oy + h - bottom)
    plot = QRectF(plot_left, plot_top, plot_right - plot_left, plot_bottom - plot_top)

    span = data.value_span()
    total_days = max(0, int(data.total_days))

    def y_of(v: float) -> float:
        return plot.bottom() - (float(v) - data.y_lower) / span * plot.height()

    def x_of(day: int) -> float:
        t = 0.5 if total_days <= 0 else day / float(total_days)
        return plot.left() + t * plot.width()

    # 网格与刻度
    grid_pen = QPen(QColor(GRID_COLOR))
    grid_pen.setWidthF(1.0)
    zero_pen = QPen(QColor("#cbd5e1"))
    zero_pen.setWidthF(1.2)
    for val, label in zip(data.y_ticks, y_tick_texts):
        yy = y_of(val)
        p.setPen(zero_pen if abs(val) < 1e-9 else grid_pen)
        p.drawLine(QPointF(plot.left(), yy), QPointF(plot.right(), yy))
    for t in data.x_ticks:
        xx = x_of(t.day_offset)
        p.setPen(grid_pen)
        p.drawLine(QPointF(xx, plot.top()), QPointF(xx, plot.bottom()))

    # 坐标轴
    axis_pen = QPen(QColor(AXIS_COLOR))
    axis_pen.setWidthF(1.3)
    p.setPen(axis_pen)
    p.drawLine(QPointF(plot.left(), plot.top()), QPointF(plot.left(), plot.bottom()))
    p.drawLine(QPointF(plot.left(), plot.bottom()), QPointF(plot.right(), plot.bottom()))

    # 纵轴刻度数字（只写数字，不写 mm）
    p.setFont(tick_font)
    p.setPen(QColor(TEXT_COLOR))
    for val, label in zip(data.y_ticks, y_tick_texts):
        yy = y_of(val)
        rect_y = QRectF(plot.left() - 8.0 - max_tick_w, yy - tick_fm.height() / 2.0,
                        max_tick_w, tick_fm.height())
        p.drawText(rect_y, int(Qt.AlignRight | Qt.AlignVCenter), label)

    # 横轴时间刻度（YYYY/MM/DD）
    for t in data.x_ticks:
        xx = x_of(t.day_offset)
        tw = tick_fm.horizontalAdvance(t.label)
        rx = xx - tw / 2.0
        rx = max(ox + 2.0, min(ox + w - tw - 2.0, rx))
        rect_x = QRectF(rx, plot.bottom() + 8.0, tw + 4.0, tick_fm.height())
        p.drawText(rect_x, int(Qt.AlignHCenter | Qt.AlignVCenter), t.label)

    # 轴标题
    p.setFont(ylabel_font)
    p.setPen(QColor(TEXT_COLOR))
    p.save()
    p.translate(ox + pad + ylabel_fm.height() / 2.0, plot.center().y())
    p.rotate(-90.0)
    p.drawText(QRectF(-plot.height() / 2.0, -ylabel_fm.height() / 2.0,
                      plot.height(), ylabel_fm.height()),
               int(Qt.AlignCenter), "位移量mm")
    p.restore()

    p.setFont(xlabel_font)
    p.setPen(QColor(TEXT_COLOR))
    x_label_rect = QRectF(plot.left(), plot.bottom() + 10.0 + tick_fm.height() + 4.0,
                          plot.width(), xlabel_fm.height() + 2.0)
    p.drawText(x_label_rect, int(Qt.AlignHCenter | Qt.AlignVCenter), "时 间")

    # 曲线
    line_width = max(1.5, min(2.8, h * 0.0022))
    marker_r = max(2.8, min(4.6, h * 0.0046))
    p.save()
    p.setClipRect(plot.adjusted(-0.5, -0.5, 0.5, 0.5))
    for series in data.series:
        color = QColor(series.color)
        coords: List[QPointF] = []
        for pt in series.points:
            day = (pt.date - data.start_date).days if data.start_date else 0
            coords.append(QPointF(x_of(day), y_of(pt.value)))
        pen = QPen(color)
        pen.setWidthF(line_width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if len(coords) >= 2:
            p.drawPolyline(QPolygonF(coords))
        shape, hollow = marker_style(series.marker_index)
        for c in coords:
            _draw_marker(p, c.x(), c.y(), marker_r, shape, hollow, series.color)
    p.restore()

    # 右侧图例（竖向排列）
    n = len(data.series)
    legend_left = plot.right() + legend_gap
    row_h = min(26.0, plot.height() / max(1, n) * 0.92)
    row_h = max(row_h, 11.0)
    total_legend_h = row_h * n
    legend_top = plot.top() + max(0.0, (plot.height() - total_legend_h) / 2.0)
    legend_px = max(9.0, min(tick_px, row_h * 0.62))
    legend_font = _font(legend_px)
    legend_fm2 = QFontMetricsF(legend_font)
    p.setFont(legend_font)
    legend_line_w = min(legend_sample_w, max(20.0, legend_sample_w * 0.8))
    for i, series in enumerate(data.series):
        cy = legend_top + (i + 0.5) * row_h
        color = QColor(series.color)
        pen = QPen(color)
        pen.setWidthF(max(1.8, line_width))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(legend_left, cy), QPointF(legend_left + legend_line_w, cy))
        shape, hollow = marker_style(series.marker_index)
        _draw_marker(p, legend_left + legend_line_w / 2.0, cy,
                     max(3.0, min(marker_r, row_h * 0.32)), shape, hollow, series.color)
        p.setPen(QColor(TEXT_COLOR))
        p.setFont(legend_font)
        text_x = legend_left + legend_line_w + 7.0
        p.drawText(QRectF(text_x, cy - legend_fm2.height() / 2.0 - 1.0,
                          max_name_w + 10.0, legend_fm2.height() + 2.0),
                   int(Qt.AlignLeft | Qt.AlignVCenter), series.point)


class ChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: Optional[ChartData] = None
        self.setMinimumSize(520, 380)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: #ffffff;")

    def set_chart_data(self, data: Optional[ChartData]):
        self.data = data
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            paint_chart(p, QRectF(self.rect()), self.data)
        finally:
            p.end()


def render_chart_image(data: ChartData, width: int = 1600, height: int = 1000) -> QImage:
    img = QImage(int(width), int(height), QImage.Format_ARGB32_Premultiplied)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    try:
        paint_chart(p, QRectF(0, 0, width, height), data)
    finally:
        p.end()
    return img


class ChartPanel(QWidget):
    def __init__(self, main, kind: str, page=None):
        super().__init__()
        self.main = main
        self.kind = kind
        self.page = page
        self.dirty = False
        self.current_title = DEFAULT_TITLES[kind]
        self._known_points: List[str] = []
        self._checked: Optional[set] = None
        self._boxes: Dict[str, QCheckBox] = {}
        self.data: Optional[ChartData] = None
        self.combos: List[Dict] = []
        self.combo_actions: Dict[int, QWidgetAction] = {}
        self.combo_items: Dict[int, ComboMenuItem] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 10, 0, 0)
        root.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel("勾选监测点后曲线实时更新："))
        self.all_btn = QPushButton("全选")
        self.none_btn = QPushButton("清空")
        self.all_btn.clicked.connect(self._select_all)
        self.none_btn.clicked.connect(self._clear_all)
        bar.addWidget(self.all_btn)
        bar.addWidget(self.none_btn)
        self.combo_btn = QPushButton("JC点自组合")
        self.combo_btn.setMinimumWidth(104)
        self.combo_menu = QMenu(self)
        self.combo_menu.setToolTipsVisible(True)
        self.combo_btn.setMenu(self.combo_menu)
        bar.addWidget(self.combo_btn)
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        bar.addWidget(self.count_label)
        bar.addStretch(1)
        self.export_btn = QPushButton("输出曲线图")
        self.export_btn.setObjectName("primaryBtn")
        self.export_btn.clicked.connect(self._open_export_dialog)
        bar.addWidget(self.export_btn)
        root.addLayout(bar)
        self.set_combos([], None)

        body = QHBoxLayout()
        body.setSpacing(10)

        left = QFrame()
        left.setObjectName("card")
        left.setFixedWidth(224)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 9, 10, 9)
        ll.setSpacing(6)
        sel_title = QLabel("监测点选择")
        sel_title.setStyleSheet("font-weight:700; color:#17365d;")
        ll.addWidget(sel_title)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self.box_host = QWidget()
        self.box_host.setStyleSheet("background: transparent;")
        self.box_grid = QGridLayout(self.box_host)
        self.box_grid.setContentsMargins(2, 2, 2, 2)
        self.box_grid.setHorizontalSpacing(8)
        self.box_grid.setVerticalSpacing(6)
        self.scroll.setWidget(self.box_host)
        ll.addWidget(self.scroll, 1)
        body.addWidget(left)

        right = QFrame()
        right.setObjectName("card")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 4, 4)
        self.chart = ChartWidget()
        rl.addWidget(self.chart, 1)
        body.addWidget(right, 1)
        root.addLayout(body, 1)

    def set_combos(self, combos: List[Dict], active_id: Optional[int]):
        """重建“JC点自组合”下拉菜单：首项“管理组合”，其后按创建顺序显示组合名称。"""
        self.combos = list(combos or [])
        self.combo_menu.clear()
        self.combo_actions = {}
        self.combo_items = {}
        start_act = self.combo_menu.addAction("管理组合")
        start_act.triggered.connect(lambda _checked=False: self._start_combo())
        for combo in self.combos:
            cid = int(combo["id"])
            name = combo.get("name", "")
            note = combo.get("note", "")
            act = QWidgetAction(self.combo_menu)
            act.setText(name)
            act.setData(cid)
            act.setCheckable(True)
            act.setChecked(cid == active_id)
            if note:
                act.setToolTip(note)
            item = ComboMenuItem(name, tooltip=note, checked=(cid == active_id),
                                 parent=self.combo_menu)
            item.label.setToolTip(note)
            act.setDefaultWidget(item)
            act.triggered.connect(lambda _checked=False, c=cid: self._select_combo(c))
            item.clicked.connect(lambda c=cid: self._on_combo_item_clicked(c))
            self.combo_menu.addAction(act)
            self.combo_actions[cid] = act
            self.combo_items[cid] = item

    def update_combo_checks(self, active_id: Optional[int]):
        for cid, item in self.combo_items.items():
            checked = int(cid) == active_id
            item.setChecked(checked)
            act = self.combo_actions.get(cid)
            if act is not None:
                act.setChecked(checked)

    def _start_combo(self):
        self.combo_menu.close()
        if self.page is not None:
            self.page.open_combo_manager_dialog()

    def _select_combo(self, combo_id: int):
        if self.page is not None:
            self.page.select_combo(combo_id)

    def _on_combo_item_clicked(self, combo_id: int):
        act = self.combo_actions.get(int(combo_id))
        self.combo_menu.close()
        if act is not None:
            act.trigger()
        else:
            self._select_combo(combo_id)

    def select_points(self, points):
        """仅勾选指定点位（组合应用）；不触发手动选择通知。"""
        self._checked = set(points) & set(self._known_points)
        for pt, cb in self._boxes.items():
            cb.blockSignals(True)
            cb.setChecked(pt in self._checked)
            cb.blockSignals(False)
        self._update_chart()

    def refresh(self, preserve: bool = True):
        e = self.main.engine
        points = points_with_series(e, self.kind)
        points.sort(key=point_seq)
        points_set = set(points)
        if self._checked is None or not preserve:
            self._checked = set(points)
        else:
            self._checked &= points_set
            for pt in points:
                if pt not in self._known_points:
                    self._checked.add(pt)
        self._known_points = list(points)
        self._rebuild_boxes(points)
        self._update_chart()
        self.dirty = False

    def _rebuild_boxes(self, points: List[str]):
        for b in self._boxes.values():
            b.setParent(None)
            b.deleteLater()
        self._boxes = {}
        while self.box_grid.count():
            item = self.box_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        cols = 2
        for i, pt in enumerate(points):
            cb = QCheckBox(pt)
            cb.setChecked(pt in (self._checked or set()))
            cb.stateChanged.connect(lambda _state, name=pt: self._toggle_point(name, _state))
            self.box_grid.addWidget(cb, i // cols, i % cols)
            self._boxes[pt] = cb
        for c in range(cols):
            self.box_grid.setColumnStretch(c, 1)
        self.box_grid.setRowStretch(self.box_grid.rowCount() + 1, 1)

    def _notify_manual(self):
        if self.page is not None:
            self.page.on_manual_selection_changed()

    def _toggle_point(self, name: str, state: int):
        if self._checked is None:
            self._checked = set()
        if state == Qt.Checked:
            self._checked.add(name)
        else:
            self._checked.discard(name)
        self._update_chart()
        self._notify_manual()

    def _select_all(self):
        self._checked = set(self._known_points)
        for pt, cb in self._boxes.items():
            cb.blockSignals(True)
            cb.setChecked(True)
            cb.blockSignals(False)
        self._update_chart()
        self._notify_manual()

    def _clear_all(self):
        self._checked = set()
        for cb in self._boxes.values():
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self._update_chart()
        self._notify_manual()

    def _update_chart(self):
        e = self.main.engine
        data = build_chart_data(e, self.kind, self._checked or set(), self.current_title)
        self.data = data
        self.chart.set_chart_data(data)
        self.export_btn.setEnabled(bool(data and data.has_data))
        n = len(data.series) if data else 0
        if data and data.error:
            self.count_label.setText("")
        elif data and data.has_data:
            self.count_label.setText(f"已选 {n} 个点")
        else:
            self.count_label.setText("")

    def _open_export_dialog(self):
        if not self.data or not self.data.has_data:
            QMessageBox.information(
                self, "提示", (self.data.error if self.data else "") or "暂无可输出的曲线图。")
            return
        dlg = ChartExportDialog(
            self, self.current_title, self.main.project_dir,
            self.main.meta.get("name", ""), self.kind)
        if dlg.exec_() != QDialog.Accepted:
            return
        title = dlg.result_title
        path = dlg.result_path
        data = build_chart_data(self.main.engine, self.kind, self._checked or set(), title)
        if not data.has_data:
            QMessageBox.warning(self, "无法输出", data.error or "当前没有可输出的曲线数据。")
            return
        try:
            img = render_chart_image(data)
            low = path.lower()
            if low.endswith((".jpg", ".jpeg")):
                img = img.convertToFormat(QImage.Format_RGB32)
            ok = img.save(path)
        except Exception as exc:
            QMessageBox.critical(self, "输出失败", f"保存曲线图失败：\n{exc}")
            return
        if not ok:
            QMessageBox.critical(self, "输出失败", f"无法写入图片文件：\n{path}")
            return
        self.current_title = title
        self.data = data
        self.chart.set_chart_data(data)
        self.main.statusBar().showMessage(f"曲线图已输出：{path}", 10000)
        QMessageBox.information(self, "输出完成", f"变化曲线图已保存：\n{path}\n图名：{title}")


class ChartPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.dirty = False
        self.combos: List[Dict] = []
        self.active_combo_id: Optional[int] = None
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 14)
        root.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("变化曲线图")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        hint = QLabel("数据取自计算核对中的换算至主滑方向位移量（水平）和累计位移量（竖向）；勾选监测点可实时调整曲线。")
        hint.setObjectName("muted")
        head.addWidget(hint, 1)
        root.addLayout(head)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabBar(AppTabBar(self.tabs, pad_h=28, min_w=170, min_h=40))
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.tabBar().setExpanding(False)
        self.h_panel = ChartPanel(main, "H", self)
        self.v_panel = ChartPanel(main, "V", self)
        self.tabs.addTab(self.h_panel, "水平位移变化曲线")
        self.tabs.addTab(self.v_panel, "竖向位移变化曲线")
        root.addWidget(self.tabs, 1)
        self.reload_combos()

    # ------------------------------------------------------- 自定义 JC 点组合
    def reload_combos(self):
        """从工程数据库重新读取组合，并同步刷新水平/竖向两边的下拉菜单。"""
        try:
            combos = self.main.db.list_point_combos()
        except Exception:
            combos = []
        self.combos = combos
        ids = {int(c["id"]) for c in combos}
        if self.active_combo_id not in ids:
            self.active_combo_id = None
        for panel in (self.h_panel, self.v_panel):
            panel.set_combos(self.combos, self.active_combo_id)

    def _combo_by_id(self, combo_id: Optional[int]) -> Optional[Dict]:
        if combo_id is None:
            return None
        for c in self.combos:
            if int(c["id"]) == int(combo_id):
                return c
        return None

    def _update_combo_checks(self):
        for panel in (self.h_panel, self.v_panel):
            panel.update_combo_checks(self.active_combo_id)

    def _available_points(self) -> List[str]:
        names = set()
        db = getattr(self.main, "db", None)
        if db is not None:
            try:
                names.update(db.points())
            except Exception:
                pass
        names.update(self.h_panel._known_points)
        names.update(self.v_panel._known_points)
        return sorted(names, key=point_seq)

    def _on_combos_changed(self):
        """管理弹窗内修改/删除/新增组合后：刷新两边菜单，并按当前组合重新勾选曲线点。"""
        self.reload_combos()
        if self.active_combo_id is not None:
            combo = self._combo_by_id(self.active_combo_id)
            if combo is not None:
                pts = set(combo["points"])
                for panel in (self.h_panel, self.v_panel):
                    panel.select_points(pts)
            else:
                self.active_combo_id = None
        self._update_combo_checks()

    def open_combo_manager_dialog(self):
        """点击“管理组合”：打开含“管理已有组合 / 新增组合”两个页签的弹窗。"""
        points = self._available_points()
        dlg = PointComboManagerDialog(self, self.main.db, points)
        dlg.combosChanged.connect(self._on_combos_changed)
        dlg.exec_()
        self._on_combos_changed()
        if dlg.last_message:
            self.main.statusBar().showMessage(dlg.last_message, 8000)

    # 兼容旧调用名称
    def open_combo_dialog(self):
        self.open_combo_manager_dialog()

    def select_combo(self, combo_id: int):
        """应用组合：取消当前勾选并仅勾选该组合内的点，水平/竖向曲线同步更新。"""
        combo = self._combo_by_id(combo_id)
        if combo is None:
            return
        self.active_combo_id = int(combo["id"])
        pts = set(combo["points"])
        for panel in (self.h_panel, self.v_panel):
            panel.select_points(pts)
        self._update_combo_checks()
        self.main.statusBar().showMessage(
            f"已应用JC点组合“{combo['name']}”（{len(pts)} 个监测点）。", 6000)

    def on_manual_selection_changed(self):
        """手动勾选/全选/清空后退出当前组合的高亮状态。"""
        if self.active_combo_id is not None:
            self.active_combo_id = None
            self._update_combo_checks()

    def refresh(self, preserve: bool = True):
        self.reload_combos()
        self.h_panel.refresh(preserve=preserve)
        self.v_panel.refresh(preserve=preserve)
        if self.active_combo_id is not None:
            combo = self._combo_by_id(self.active_combo_id)
            if combo is not None:
                pts = set(combo["points"])
                self.h_panel.select_points(pts)
                self.v_panel.select_points(pts)
            else:
                self.active_combo_id = None
        self._update_combo_checks()
        self.dirty = False

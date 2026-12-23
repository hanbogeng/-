# -*- coding: utf-8 -*-
"""主窗口内的功能页面：工程概览、数据汇总、计算核对、报表输出。"""
from __future__ import annotations

import datetime as _dt
import os
from typing import Dict, List, Optional, Tuple

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QBrush, QColor, QDesktopServices
from PyQt5.QtCore import QUrl
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.calculator import CalcEngine, excel_round
from core.validators import validate_number_cell
from ui.dialogs import AnomalyNoteDialog, ExportDialog, ReportDoneDialog
from ui.widgets import AppTabBar

BG_VALID = QColor("#ffffff")
BG_MISSING = QColor("#fde8e8")
BG_CARRIED = QColor("#fff3dc")
BG_BEFORE = QColor("#f1f3f5")
BG_MARKED = QColor("#fff1f0")


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        else:
            sub = item.layout()
            if sub is not None:
                _clear_layout(sub)


def _fmt(v: Optional[float], nd: int, dash: str = "—") -> str:
    """按 Excel ROUND 口径（四舍五入）显示数值，与报表输出保持一致。"""
    if v is None:
        return dash
    text = f"{excel_round(v, nd):.{nd}f}"
    if text.startswith("-") and float(text) == 0:
        text = text[1:]
    return text


# =============================================================================
# 工程概览
# =============================================================================
class OverviewPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setObjectName("pageRoot")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        content = QWidget()
        content.setObjectName("pageRoot")
        scroll.setWidget(content)
        root = QVBoxLayout(content)
        root.setContentsMargins(24, 14, 24, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("工程概览")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        head.addStretch(1)
        root.addLayout(head)

        # 快捷操作
        quick = QHBoxLayout()
        quick.setSpacing(10)
        b1 = QPushButton("手动输入本次观测")
        b2 = QPushButton("导入 Excel 表格")
        b3 = QPushButton("查看计算结果")
        b_chart = QPushButton("查看变化曲线图")
        b4 = QPushButton("输出监测报表")
        b4.setObjectName("primaryBtn")
        b1.clicked.connect(self.main.action_manual_input)
        b2.clicked.connect(self.main.action_import_table)
        b3.clicked.connect(lambda: self.main.show_tab(2))
        b_chart.clicked.connect(lambda: self.main.show_tab(3))
        b4.clicked.connect(lambda: self.main.show_tab(4))
        for b in (b1, b2, b3, b_chart, b4):
            quick.addWidget(b)
        quick.addStretch(1)
        root.addLayout(quick)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.cards: Dict[str, QLabel] = {}
        specs = [
            ("name", "工程名称"),
            ("path", "工程文件"),
            ("points", "监测点数量"),
            ("policy", "缺失数据处理"),
            ("h_rounds", "水平位移观测"),
            ("v_rounds", "竖向位移观测"),
            ("date_range", "观测日期范围"),
            ("missing", "原始数据缺失 / 异常标记"),
        ]
        for idx, (key, title_txt) in enumerate(specs):
            card = QFrame()
            card.setObjectName("card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 8, 14, 9)
            cl.setSpacing(3)
            tl = QLabel(title_txt)
            tl.setObjectName("cardTitle")
            vl = QLabel("—")
            vl.setObjectName("cardValue")
            vl.setWordWrap(True)
            if key == "path":
                vl.setStyleSheet("font-size: 9.5pt; font-weight: 600; color: #12325c;")
            elif key in ("name", "date_range", "missing"):
                vl.setStyleSheet("font-size: 10pt; font-weight: 600; color: #12325c;")
            cl.addWidget(tl)
            cl.addWidget(vl)
            cl.addStretch(1)
            grid.addWidget(card, idx // 4, idx % 4)
            self.cards[key] = vl
        for c in range(4):
            grid.setColumnStretch(c, 1)
        root.addLayout(grid)

        # 主滑方向设置状态（整行卡片）
        slide_card = QFrame()
        slide_card.setObjectName("card")
        scl = QVBoxLayout(slide_card)
        scl.setContentsMargins(14, 8, 14, 9)
        scl.setSpacing(3)
        slide_title = QLabel("主滑方向（水平位移投影）")
        slide_title.setObjectName("cardTitle")
        slide_val = QLabel("—")
        slide_val.setObjectName("cardValue")
        slide_val.setWordWrap(True)
        slide_val.setStyleSheet("font-size: 10pt; font-weight: 600; color: #12325c;")
        scl.addWidget(slide_title)
        scl.addWidget(slide_val)
        grid.addWidget(slide_card, 2, 0, 1, 4)
        self.cards["main_slide"] = slide_val

        body = QHBoxLayout()
        body.setSpacing(12)

        calc_box = QGroupBox("计算口径")
        cb = QVBoxLayout(calc_box)
        cb.setSpacing(6)
        calc_text = QLabel(
            "水平位移：本次位移 X1 = 1000×(本次X−上次X)，Y1 同理；累计位移 X2 = 1000×(本次X−初始X)，Y2 同理；"
            "换算至主滑方向位移 S = X2×cos(α) + Y2×sin(α)（α 为主滑方向角度，在“工程设置”中填写，无默认值）；"
            "平均变化速率 = |换算位移| ÷（本次日期−该点首次观测日期）。未设置主滑方向时不计算水平位移的"
            "换算至主滑方向位移量和平均变化速率。\n"
            "竖向位移：本次位移 = 1000×(本次H−上次H)；累计位移 = 1000×(本次H−初始H)；"
            "平均变化速率 = |累计位移| ÷（本次日期−该点首次观测日期）。\n"
            "新增点以其第一次开始监测的值为初始值并起算天数；第1次观测为初始值采集。点位中断后恢复观测的首期，"
            "均以恢复后的首个观测值作为新初始值，累计位移保留中断前的数值并在此基础上继续累加（缺失期按工程设置显示“延续上次”或“留空”）。"
            "统计时最大累计位移保留 1 位小数、"
            "最大平均变化速率保留 2 位小数，均按绝对值比较。"
        )
        calc_text.setWordWrap(True)
        calc_text.setStyleSheet("color:#374151; line-height:150%;")
        cb.addWidget(calc_text, 0, Qt.AlignTop)
        body.addWidget(calc_box, 3)

        flow_box = QGroupBox("使用流程")
        fb = QVBoxLayout(flow_box)
        flow = QLabel(
            "1. 数据输入：窗口左上角“数据输入”可选择“手动输入”新增一次观测，或“输入表格”导入 Excel 监测数据表"
            "（支持分段提交：按表头“第N次 / 观测值N”自动续接当前期次；重复提交已有期次时逐项校验，数据一致不重复累加，不一致时由您选择保留原数据或覆盖）。\n"
            "2. 数据汇总：在“数据汇总”中查看/修改往期数据与观测日期，修改后自动重新计算并保存到工程数据库。\n"
            "3. 计算核对：在“计算核对”中按观测期次查看计算值；计算结果只读，可对存疑点位标记异常并填写备注。\n"
            "4. 变化曲线图：根据计算出的换算至主滑方向位移量（水平）或累计位移量（竖向）绘制曲线，勾选监测点可实时调整，可自定义图名输出图片。\n"
            "5. 报表输出：在“报表输出”中选择全部或指定期次范围，生成包含水平/竖向两个工作表的监测报表。"
        )
        flow.setWordWrap(True)
        flow.setStyleSheet("color:#374151; line-height:160%;")
        fb.addWidget(flow, 0, Qt.AlignTop)
        body.addWidget(flow_box, 2)
        root.addLayout(body)
        root.addStretch(1)

    def refresh(self):
        m = self.main.meta
        e: CalcEngine = self.main.engine
        st = e.stats()
        self.cards["name"].setText(m.get("name", "") or "—")
        self.cards["path"].setText(self.main.db.path)
        self.cards["points"].setText(f"{st['points']} 个")
        self.cards["points"].setToolTip(f"水平位移监测点 {st['h_points']} 个；竖向位移监测点 {st['v_points']} 个。")
        self.cards["policy"].setText("延续上次" if e.policy == "carry" else "留空")
        self.cards["policy"].setToolTip("缺失数据的计算处理方式，可在“工程设置”中修改。")
        self.cards["h_rounds"].setText(
            f"{st['h_rounds']} 次" + (f"（1～{st['h_max_obs']}）" if st["h_max_obs"] else ""))
        self.cards["v_rounds"].setText(
            f"{st['v_rounds']} 次" + (f"（1～{st['v_max_obs']}）" if st["v_max_obs"] else ""))
        dates = []
        for k in sorted(set(e.h_rounds) | set(e.v_rounds)):
            d = e.dates.get(k)
            if d:
                dates.append(d)
        if dates:
            self.cards["date_range"].setText(f"{min(dates)} ～ {max(dates)}")
        else:
            self.cards["date_range"].setText("—（请在“数据汇总”中补充观测日期）" if (e.h_rounds or e.v_rounds) else "—")
        self.cards["missing"].setText(
            f"水平缺失 {st['h_missing']} 格 / 竖向缺失 {st['v_missing']} 格；异常标记 {st['marks']} 处")
        angle = e.main_slide_angle
        if angle is None:
            self.cards["main_slide"].setText("未设置（请在“工程设置”中填写主滑方向角度 α，无需默认值）")
        else:
            self.cards["main_slide"].setText(
                f"α = {angle:g}°　换算公式：S = ΔX·cos(α) + ΔY·sin(α)")
        self.cards["main_slide"].setToolTip("主滑方向用于将水平位移 X/Y 投影到主滑方向；未设置时不计算换算至主滑方向位移量和平均变化速率。")


# =============================================================================
# 数据汇总
# =============================================================================
class DataPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setObjectName("pageRoot")
        self._loading = False
        self.dirty = False
        self._h_points: List[str] = []
        self._v_points: List[str] = []
        self._h_max_obs = 0
        self._v_max_obs = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 14)
        root.setSpacing(9)

        head = QHBoxLayout()
        title = QLabel("数据汇总")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        hint = QLabel("双击单元格可直接修正往期数据；留空表示删除该值。修改会立即保存并自动重新计算。")
        hint.setObjectName("muted")
        head.addWidget(hint, 1)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(8)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabBar(AppTabBar(self.tabs, pad_h=22, min_w=96, min_h=40))
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.tabBar().setExpanding(False)
        self.h_table = self._make_matrix_table()
        self.v_table = self._make_matrix_table()
        self.tabs.addTab(self.h_table, "水平位移监测数据（X / Y）")
        self.tabs.addTab(self.v_table, "竖向位移监测数据（H）")
        split.addWidget(self.tabs)

        # 右侧观测日期面板
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(4, 4, 2, 2)
        rl.setSpacing(6)
        rt = QLabel("观测日期")
        rt.setObjectName("sectionTitle")
        rl.addWidget(rt)
        rn = QLabel("日期可按 YYYY-MM-DD 修改；平均变化速率以“本次日期 − 该点首次观测日期”的天数计算。")
        rn.setObjectName("muted")
        rn.setWordWrap(True)
        rl.addWidget(rn)
        self.date_table = QTableWidget(0, 2)
        self.date_table.setHorizontalHeaderLabels(["期次", "观测日期"])
        self.date_table.verticalHeader().setVisible(False)
        self.date_table.setAlternatingRowColors(True)
        self.date_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.date_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.date_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.date_table.setColumnWidth(0, 58)
        self.date_table.itemChanged.connect(self._on_date_changed)
        rl.addWidget(self.date_table, 1)
        right.setMinimumWidth(205)
        right.setMaximumWidth(245)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        root.addWidget(split, 1)

        self.h_table.itemChanged.connect(lambda it: self._on_cell_changed("H", it))
        self.v_table.itemChanged.connect(lambda it: self._on_cell_changed("V", it))

    def _make_matrix_table(self):
        t = QTableWidget(0, 0)
        t.verticalHeader().setVisible(False)
        t.setAlternatingRowColors(False)
        t.setSelectionBehavior(QAbstractItemView.SelectItems)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.horizontalHeader().setFixedHeight(48)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        t.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        return t

    # ------------------------------------------------------------------ build
    def refresh(self):
        self._loading = True
        try:
            e: CalcEngine = self.main.engine
            db = self.main.db
            self._h_points = db.points()
            self._v_points = list(self._h_points)
            self._build_h_table(e)
            self._build_v_table(e)
            self._build_date_table()
            self.dirty = False
        finally:
            self._loading = False
        self.refresh_styles()

    def _build_h_table(self, e: CalcEngine):
        t = self.h_table
        max_obs = e.h_max_obs
        self._h_max_obs = max_obs
        points = self._h_points
        raw = self.main.db.load_h_raw()
        cols = 1 + 2 * max_obs
        t.setColumnCount(cols)
        labels = ["点号"]
        for k in range(1, max_obs + 1):
            labels.append(f"第{k}次\nX")
            labels.append(f"第{k}次\nY")
        t.setHorizontalHeaderLabels(labels)
        t.setRowCount(len(points))
        t.setColumnWidth(0, 68)
        for k in range(1, max_obs + 1):
            t.setColumnWidth(2 * k - 1, 150)
            t.setColumnWidth(2 * k, 150)
        for r, pt in enumerate(points):
            t.setRowHeight(r, 26)
            name_item = QTableWidgetItem(pt)
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
            name_item.setTextAlignment(Qt.AlignCenter)
            name_item.setBackground(QBrush(QColor("#eef2f7")))
            f = name_item.font()
            f.setBold(True)
            name_item.setFont(f)
            t.setItem(r, 0, name_item)
            mp = raw.get(pt, {})
            for k in range(1, max_obs + 1):
                x, y = mp.get(k, (None, None))
                for comp, val in (("x", x), ("y", y)):
                    c = 1 + 2 * (k - 1) + (0 if comp == "x" else 1)
                    item = QTableWidgetItem("" if val is None else f"{val:.4f}")
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    item.setData(Qt.UserRole, None if val is None else float(val))
                    t.setItem(r, c, item)

    def _build_v_table(self, e: CalcEngine):
        t = self.v_table
        max_obs = e.v_max_obs
        self._v_max_obs = max_obs
        points = self._v_points
        raw = self.main.db.load_v_raw()
        cols = 1 + max_obs
        t.setColumnCount(cols)
        labels = ["点号"] + [f"第{k}次\nH" for k in range(1, max_obs + 1)]
        t.setHorizontalHeaderLabels(labels)
        t.setRowCount(len(points))
        t.setColumnWidth(0, 68)
        for k in range(1, max_obs + 1):
            t.setColumnWidth(k, 150)
        for r, pt in enumerate(points):
            t.setRowHeight(r, 26)
            name_item = QTableWidgetItem(pt)
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
            name_item.setTextAlignment(Qt.AlignCenter)
            name_item.setBackground(QBrush(QColor("#eef2f7")))
            f = name_item.font()
            f.setBold(True)
            name_item.setFont(f)
            t.setItem(r, 0, name_item)
            mp = raw.get(pt, {})
            for k in range(1, max_obs + 1):
                val = mp.get(k)
                item = QTableWidgetItem("" if val is None else f"{val:.4f}")
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setData(Qt.UserRole, None if val is None else float(val))
                t.setItem(r, k, item)

    def _build_date_table(self):
        t = self.date_table
        rows = self.main.db.rounds_overview()
        t.blockSignals(True)
        t.setRowCount(len(rows))
        for r, (k, date_iso) in enumerate(rows):
            it0 = QTableWidgetItem(f"第{k}次")
            it0.setFlags(it0.flags() & ~Qt.ItemIsEditable)
            it0.setTextAlignment(Qt.AlignCenter)
            t.setItem(r, 0, it0)
            it1 = QTableWidgetItem(date_iso or "")
            it1.setTextAlignment(Qt.AlignCenter)
            it1.setData(Qt.UserRole, date_iso or "")
            if not date_iso:
                it1.setToolTip("尚未设置日期，点击填写 YYYY-MM-DD")
            t.setItem(r, 1, it1)
            t.setRowHeight(r, 24)
        t.blockSignals(False)

    # ------------------------------------------------------------------ styles
    def refresh_styles(self):
        if self._loading:
            return
        self._loading = True
        try:
            e: CalcEngine = self.main.engine
            db = self.main.db
            h_raw = db.load_h_raw()
            v_raw = db.load_v_raw()

            h_status: Dict[Tuple[str, int], str] = {}
            for k in e.h_rounds:
                b = e.h_block(k)
                if b:
                    for res in b.results:
                        h_status[(res.point, k)] = res.status
            v_status: Dict[Tuple[str, int], str] = {}
            for k in e.v_rounds:
                b = e.v_block(k)
                if b:
                    for res in b.results:
                        v_status[(res.point, k)] = res.status

            # 水平表
            t = self.h_table
            for r, pt in enumerate(self._h_points):
                mp = h_raw.get(pt, {})
                first = e.h_starts.get(pt)
                for k in range(1, self._h_max_obs + 1):
                    x, y = mp.get(k, (None, None))
                    pair_ok = x is not None and y is not None
                    for comp, val, col in (("x", x, 1 + 2 * (k - 1)), ("y", y, 1 + 2 * (k - 1) + 1)):
                        item = t.item(r, col)
                        if item is None:
                            continue
                        if pair_ok:
                            item.setBackground(QBrush(BG_VALID))
                            item.setToolTip("")
                        elif first is None or k < first:
                            item.setBackground(QBrush(BG_BEFORE))
                            item.setToolTip("该点尚未开始监测（此单元格可录入数据）")
                        else:
                            st = h_status.get((pt, k), "missing")
                            if st == "carried":
                                item.setBackground(QBrush(BG_CARRIED))
                                item.setToolTip("该次观测缺失，计算时按“延续上次”处理")
                            else:
                                item.setBackground(QBrush(BG_MISSING))
                                if not pair_ok and (x is not None or y is not None):
                                    item.setToolTip("坐标不完整（X、Y 必须同时有值），按缺失处理")
                                else:
                                    item.setToolTip("该次观测缺失，计算时按“留空”处理")
            # 竖向表
            t = self.v_table
            for r, pt in enumerate(self._v_points):
                mp = v_raw.get(pt, {})
                first = e.v_starts.get(pt)
                for k in range(1, self._v_max_obs + 1):
                    item = t.item(r, k)
                    if item is None:
                        continue
                    val = mp.get(k)
                    if val is not None:
                        item.setBackground(QBrush(BG_VALID))
                        item.setToolTip("")
                    elif first is None or k < first:
                        item.setBackground(QBrush(BG_BEFORE))
                        item.setToolTip("该点尚未开始监测（此单元格可录入数据）")
                    else:
                        st = v_status.get((pt, k), "missing")
                        if st == "carried":
                            item.setBackground(QBrush(BG_CARRIED))
                            item.setToolTip("该次观测缺失，计算时按“延续上次”处理")
                        else:
                            item.setBackground(QBrush(BG_MISSING))
                            item.setToolTip("该次观测缺失，计算时按“留空”处理")
        finally:
            self._loading = False

    # ------------------------------------------------------------------ edits
    def _revert_item(self, item: QTableWidgetItem, old_val: Optional[float]):
        self._loading = True
        try:
            item.setText("" if old_val is None else f"{old_val:.4f}")
        finally:
            self._loading = False

    def _on_cell_changed(self, kind: str, item: QTableWidgetItem):
        if self._loading or item is None:
            return
        table = self.h_table if kind == "H" else self.v_table
        r = item.row()
        c = item.column()
        if c == 0:
            return
        if kind == "H":
            points = self._h_points
            if r >= len(points):
                return
            point = points[r]
            k = (c - 1) // 2 + 1
            comp = "x" if (c - 1) % 2 == 0 else "y"
            field_label = "X" if comp == "x" else "Y"
        else:
            points = self._v_points
            if r >= len(points):
                return
            point = points[r]
            k = c
            comp = "h"
            field_label = "H"
        old_val = item.data(Qt.UserRole)
        raw_text = item.text()
        val, err, _chars = validate_number_cell(raw_text)
        if err:
            self._revert_item(item, old_val)
            QMessageBox.warning(
                self, "输入不合法",
                f"{point} 第{k}次观测 {field_label} 的输入不合法：\n“{raw_text}”\n\n{err}\n\n"
                "只允许非负数字与小数点，不能包含字母、正负号或空格。")
            return
        new_val = val
        if new_val == old_val:
            self._loading = True
            item.setText("" if new_val is None else f"{new_val:.4f}")
            self._loading = False
            return
        self._loading = True
        try:
            if kind == "H":
                self.main.db.set_h_component(point, k, comp, new_val)
            else:
                self.main.db.set_v_value(point, k, new_val)
            item.setData(Qt.UserRole, new_val)
            item.setText("" if new_val is None else f"{new_val:.4f}")
        except Exception as exc:
            self._revert_item(item, old_val)
            self._loading = False
            QMessageBox.critical(self, "保存失败", f"修改数据时发生错误：\n{exc}")
            return
        self._loading = False
        self.main.on_data_edited()

    def _on_date_changed(self, item: QTableWidgetItem):
        if self._loading or item is None:
            return
        r = item.row()
        if item.column() != 1:
            return
        raw = item.text().strip()
        old_iso = item.data(Qt.UserRole) or ""
        if raw == "":
            new_iso = ""
        else:
            s = raw.replace("/", "-").replace(".", "-")
            ok = False
            dt = None
            try:
                dt = _dt.datetime.strptime(s, "%Y-%m-%d").date()
                ok = True
            except Exception:
                for fmt in ("%Y-%m-%d",):
                    pass
            if not ok:
                # 兼容 2025-1-5 这类非零填充
                try:
                    parts = s.split("-")
                    if len(parts) == 3:
                        dt = _dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
                        ok = True
                except Exception:
                    ok = False
            if not ok:
                self._loading = True
                try:
                    item.setText(old_iso)
                finally:
                    self._loading = False
                QMessageBox.warning(self, "日期不合法", f"“{raw}”不是有效日期，请输入 YYYY-MM-DD。")
                return
            new_iso = dt.isoformat()
        if new_iso == old_iso:
            self._loading = True
            item.setText(new_iso)
            item.setData(Qt.UserRole, new_iso)
            self._loading = False
            return
        round_no = r + 1
        self._loading = True
        try:
            self.main.db.set_round_date(round_no, new_iso or None)
            item.setText(new_iso)
            item.setData(Qt.UserRole, new_iso)
            item.setToolTip("" if new_iso else "尚未设置日期，点击填写 YYYY-MM-DD")
        finally:
            self._loading = False
        self.main.on_data_edited()


# =============================================================================
# 计算核对
# =============================================================================
H_COLS = ["点号", "状态", "初始X", "初始Y", "本次X", "本次Y", "上次X", "上次Y",
          "本次位移X", "本次位移Y", "累计X", "累计Y", "主滑方向位移", "平均变化速率", "备注"]
V_COLS = ["点号", "状态", "初始值", "本次监测值", "上次监测值",
          "本次位移量", "累计位移量", "平均变化速率", "备注"]


class CalcPanel(QWidget):
    def __init__(self, main, kind: str):
        super().__init__()
        self.main = main
        self.kind = kind
        self._row_points: List[str] = []
        self._current_round: Optional[int] = None
        self._loading_combo = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 10, 0, 0)
        root.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(QLabel("观测期次："))
        self.combo = QComboBox()
        self.combo.setMinimumWidth(270)
        self.combo.currentIndexChanged.connect(self._on_combo)
        bar.addWidget(self.combo)
        self.prev_btn = QPushButton("上一期")
        self.next_btn = QPushButton("下一期")
        self.prev_btn.clicked.connect(lambda: self._step(-1))
        self.next_btn.clicked.connect(lambda: self._step(1))
        bar.addWidget(self.prev_btn)
        bar.addWidget(self.next_btn)
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        bar.addWidget(self.count_label)
        bar.addStretch(1)
        self.mark_btn = QPushButton("标记异常…")
        self.unmark_btn = QPushButton("取消异常标记")
        self.mark_btn.clicked.connect(self._mark)
        self.unmark_btn.clicked.connect(self._unmark)
        bar.addWidget(self.mark_btn)
        bar.addWidget(self.unmark_btn)
        root.addLayout(bar)

        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 0)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setFixedHeight(48)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.stack.addWidget(self.table)
        self.placeholder = QLabel("该类型暂无监测数据，请点击左上角“数据输入”录入或导入。")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setObjectName("muted")
        self.placeholder.setStyleSheet("font-size:10.5pt; color:#8a94a6; padding:40px;")
        self.stack.addWidget(self.placeholder)
        root.addWidget(self.stack, 1)

        self.summary_box = QGroupBox("数据分析与说明")
        sl = QVBoxLayout(self.summary_box)
        sl.setContentsMargins(10, 8, 10, 8)
        self.summary_text = QPlainTextEdit()
        self.summary_text.setReadOnly(True)
        self.summary_text.setFixedHeight(112)
        self.summary_text.setStyleSheet("border: none; background: transparent; color:#374151;")
        sl.addWidget(self.summary_text)
        root.addWidget(self.summary_box)

    def _rounds(self) -> List[int]:
        e = self.main.engine
        return list(e.h_rounds if self.kind == "H" else e.v_rounds)

    def refresh(self, preserve: bool = True):
        e = self.main.engine
        rounds = self._rounds()
        old_round = self._current_round if preserve else None
        self._loading_combo = True
        self.combo.blockSignals(True)
        self.combo.clear()
        for k in rounds:
            d = e.dates.get(k)
            self.combo.addItem(f"第{k}次　{d if d else '（无日期）'}", k)
        if rounds:
            target = old_round if (old_round is not None and old_round in rounds) else rounds[-1]
            self.combo.setCurrentIndex(rounds.index(target))
        self.combo.blockSignals(False)
        self._loading_combo = False
        has_data = bool(rounds)
        self.combo.setEnabled(has_data)
        self.prev_btn.setEnabled(has_data)
        self.next_btn.setEnabled(has_data)
        self.mark_btn.setEnabled(has_data)
        self.unmark_btn.setEnabled(has_data)
        if not has_data:
            self._current_round = None
            self.stack.setCurrentIndex(1)
            self.summary_box.setVisible(False)
            self.count_label.setText("")
            return
        self.stack.setCurrentIndex(0)
        self.summary_box.setVisible(True)
        self._current_round = self.combo.currentData()
        self._render()

    def _on_combo(self, _idx: int):
        if self._loading_combo:
            return
        self._current_round = self.combo.currentData()
        self._render()

    def _step(self, delta: int):
        i = self.combo.currentIndex() + delta
        if 0 <= i < self.combo.count():
            self.combo.setCurrentIndex(i)

    def _render(self):
        k = self._current_round
        if k is None:
            return
        e = self.main.engine
        block = e.h_block(k) if self.kind == "H" else e.v_block(k)
        if block is None:
            return
        cols = H_COLS if self.kind == "H" else V_COLS
        t = self.table
        t.clear()
        t.setColumnCount(len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.setRowCount(len(block.results))
        self._row_points = [r.point for r in block.results]
        widths = ([66, 142, 150, 150, 150, 150, 150, 150, 114, 114, 104, 104, 140, 140, 190]
                  if self.kind == "H" else
                  [66, 142, 150, 150, 150, 116, 116, 140, 190])
        for c, w in enumerate(widths):
            if c == len(widths) - 1:
                continue
            t.setColumnWidth(c, w)
        status_labels = {
            "initial": "初始值",
            "new": "新增点初始",
            "ok": "正常",
            "carried": "延续上次",
            "missing": "缺失（留空）",
            "resumed": "续测（新初始）",
        }
        for i, res in enumerate(block.results):
            t.setRowHeight(i, 26)
            key = (self.kind, k, res.point)
            marked = key in e.marks
            note = (e.marks.get(key, "") or "").strip()
            if self.kind == "H":
                if res.status == "new":
                    vals = [
                        res.point, status_labels[res.status],
                        _fmt(res.init_x, 4), _fmt(res.init_y, 4),
                        "—", "—", "—", "—", "—", "—", "—", "—", "—", "—",
                        f"异常：{note}" if marked and note else ("异常" if marked else ""),
                    ]
                elif res.status == "missing":
                    vals = [res.point, status_labels[res.status]] + ["—"] * 12 + [
                        f"异常：{note}" if marked and note else ("异常" if marked else "")]
                else:
                    st = status_labels[res.status]
                    if res.status == "ok" and res.rate is None:
                        if e.main_slide_angle is None:
                            st = "正常·未设主滑方向"
                        else:
                            st = "正常·缺日期"
                    vals = [
                        res.point, st,
                        _fmt(res.init_x, 4), _fmt(res.init_y, 4),
                        _fmt(res.cur_x, 4), _fmt(res.cur_y, 4),
                        _fmt(res.prev_x, 4), _fmt(res.prev_y, 4),
                        _fmt(res.inc_x, 1), _fmt(res.inc_y, 1),
                        _fmt(res.cum_x, 1), _fmt(res.cum_y, 1),
                        _fmt(res.proj, 1), _fmt(res.rate, 2),
                        f"异常：{note}" if marked and note else ("异常" if marked else ""),
                    ]
            else:
                if res.status == "new":
                    vals = [res.point, status_labels[res.status], _fmt(res.init_h, 4)] + ["—"] * 5 + [
                        f"异常：{note}" if marked and note else ("异常" if marked else "")]
                elif res.status == "missing":
                    vals = [res.point, status_labels[res.status]] + ["—"] * 6 + [
                        f"异常：{note}" if marked and note else ("异常" if marked else "")]
                else:
                    st = status_labels[res.status]
                    if res.status == "ok" and res.rate is None:
                        st = "正常·缺日期"
                    vals = [
                        res.point, st,
                        _fmt(res.init_h, 4), _fmt(res.cur_h, 4), _fmt(res.prev_h, 4),
                        _fmt(res.inc_h, 1), _fmt(res.cum_h, 1), _fmt(res.rate, 2),
                        f"异常：{note}" if marked and note else ("异常" if marked else ""),
                    ]
            for c, text in enumerate(vals):
                item = QTableWidgetItem(str(text))
                item.setTextAlignment(Qt.AlignCenter if c in (0, 1) else
                                      (Qt.AlignLeft | Qt.AlignVCenter if c == len(vals) - 1 else
                                       Qt.AlignRight | Qt.AlignVCenter))
                if marked:
                    item.setBackground(QBrush(BG_MARKED))
                elif res.status == "carried":
                    item.setBackground(QBrush(BG_CARRIED))
                elif res.status == "missing":
                    item.setBackground(QBrush(BG_MISSING))
                elif res.status == "new":
                    item.setBackground(QBrush(QColor("#f4f8ff")))
                t.setItem(i, c, item)
        t.resizeRowsToContents()
        if k == 1:
            self.count_label.setText(f"共 {len(block.results)} 个点（初始值采集）")
        else:
            self.count_label.setText(
                f"共 {len(block.results)} 个点，有效位移点 {block.valid_count} 个")
        lines = [f"数据分析：{block.analysis_text}", f"说明：{block.note_text}"]
        self.summary_text.setPlainText("\n".join(lines))

    def _mark(self):
        k = self._current_round
        row = self.table.currentRow()
        if k is None:
            return
        if row < 0 or row >= len(self._row_points):
            QMessageBox.information(self, "提示", "请先在表格中选择需要标记异常的点位所在行。")
            return
        point = self._row_points[row]
        e = self.main.engine
        old = e.marks.get((self.kind, k, point), "")
        dlg = AnomalyNoteDialog(self, f"标记异常 — {point}（第{k}次观测）", old or "")
        if dlg.exec_() != QDialog.Accepted:
            return
        self.main.db.set_mark(self.kind, k, point, dlg.note)
        self.main.reload_after_mark(f"已标记异常：{point}（第{k}次观测）")

    def _unmark(self):
        k = self._current_round
        row = self.table.currentRow()
        if k is None:
            return
        if row < 0 or row >= len(self._row_points):
            QMessageBox.information(self, "提示", "请先选择需要取消异常标记的点位所在行。")
            return
        point = self._row_points[row]
        e = self.main.engine
        if (self.kind, k, point) not in e.marks:
            QMessageBox.information(self, "提示", f"{point}（第{k}次观测）尚未标记异常。")
            return
        self.main.db.remove_mark(self.kind, k, point)
        self.main.reload_after_mark(f"已取消异常标记：{point}（第{k}次观测）")


class CalcPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.dirty = False
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 14)
        root.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("计算核对")
        title.setObjectName("sectionTitle")
        head.addWidget(title)
        hint = QLabel("计算结果为只读，不允许修改；如发现数据存疑，可选中点位所在行后“标记异常”。")
        hint.setObjectName("muted")
        head.addWidget(hint, 1)
        root.addLayout(head)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabBar(AppTabBar(self.tabs, pad_h=28, min_w=140, min_h=40))
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.tabBar().setExpanding(False)
        self.h_panel = CalcPanel(main, "H")
        self.v_panel = CalcPanel(main, "V")
        self.tabs.addTab(self.h_panel, "水平位移计算结果")
        self.tabs.addTab(self.v_panel, "竖向位移计算结果")
        root.addWidget(self.tabs, 1)

    def refresh(self, preserve: bool = True):
        self.h_panel.refresh(preserve=preserve)
        self.v_panel.refresh(preserve=preserve)
        self.dirty = False


# =============================================================================
# 报表输出
# =============================================================================
class ExportPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.dirty = False
        self.setObjectName("pageRoot")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)
        title = QLabel("报表输出")
        title.setObjectName("sectionTitle")
        root.addWidget(title)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 16, 14)
        cl.setSpacing(8)
        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("font-size:10pt; line-height:150%;")
        cl.addWidget(self.info_label)
        self.dir_label = QLabel("")
        self.dir_label.setObjectName("muted")
        self.dir_label.setWordWrap(True)
        cl.addWidget(self.dir_label)
        root.addWidget(card)

        btns = QHBoxLayout()
        self.export_btn = QPushButton("生成监测报表…")
        self.export_btn.setObjectName("primaryBtn")
        self.export_btn.clicked.connect(self._open_dialog)
        open_dir = QPushButton("打开工程输出目录")
        open_dir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.main.project_dir)))
        btns.addWidget(self.export_btn)
        btns.addWidget(open_dir)
        btns.addStretch(1)
        root.addLayout(btns)

        box = QGroupBox("输出说明")
        bl = QVBoxLayout(box)
        desc = QLabel(
            "· 输出为一个 .xlsx 文件，包含“水平位移监测报表”（A4 横向）和“竖向位移监测报表”（A4 纵向）两个工作表。\n"
            "· 每期观测独立成表并分页，每期均打印初始值、本次/上次监测值、本次位移量、累计位移量、"
            "换算至主滑方向位移（水平）、平均变化速率及数据分析结论。\n"
            "· 选择“全部已有观测”输出全部期次；选择“第 X 次到第 Y 次”仅输出所选范围内的期次，"
            "每期的累计位移仍以该点当时的初始值起算（每期独立成表）。\n"
            "· 已标记异常的点位及其备注会写入对应期报表的“说明”中；缺失数据按工程当前策略（延续上次/留空）呈现。\n"
            "· 报表默认保存在工程文件所在目录，可在输出弹窗中修改保存路径。"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("color:#374151; line-height:160%;")
        bl.addWidget(desc)
        root.addWidget(box)
        root.addStretch(1)

    def refresh(self):
        e: CalcEngine = self.main.engine
        st = e.stats()
        meta = self.main.meta
        policy = "延续上次" if e.policy == "carry" else "留空"
        self.info_label.setText(
            f"工程：{meta.get('name', '')}\n"
            f"当前数据：水平位移 {st['h_rounds']} 次观测（{st['h_points']} 个点），"
            f"竖向位移 {st['v_rounds']} 次观测（{st['v_points']} 个点）；缺失数据策略：{policy}；异常标记 {st['marks']} 处。"
        )
        self.dir_label.setText(f"默认输出目录：{self.main.project_dir}")
        self.export_btn.setEnabled(bool(st["h_rounds"] or st["v_rounds"]))
        self.dirty = False

    def _open_dialog(self):
        e: CalcEngine = self.main.engine
        max_round = max(int(e.h_max_obs or 0), int(e.v_max_obs or 0), int(self.main.db.max_round() or 0))
        if max_round <= 0 or not (e.h_rounds or e.v_rounds):
            QMessageBox.information(self, "提示", "当前工程还没有监测数据，请先录入或导入数据。")
            return
        dlg = ExportDialog(self, self.main.meta.get("name", "监测工程"), self.main.project_dir,
                           max_round, e.h_rounds, e.v_rounds)
        if dlg.exec_() != QDialog.Accepted:
            return
        start, end = dlg.result_range
        out_path = dlg.result_path
        self.main.run_export(start, end, out_path)

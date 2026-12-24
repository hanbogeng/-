# -*- coding: utf-8 -*-
"""各类对话框：新建/设置工程、校验结果、缺失策略、手动输入、报表输出等。"""
from __future__ import annotations

import datetime as _dt
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from PyQt5.QtCore import QDate, Qt, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.calculator import parse_main_slide_angle
from core.db import ProjectError
from core.validators import point_seq, validate_number_cell
from ui.widgets import AppTabBar


def _invalid_filename(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*]+', "_", name.strip())
    return s or "监测工程"


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setWordWrap(True)
    return lab


def _title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sectionTitle")
    return lab


class NewProjectDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新建监测工程")
        self.setMinimumWidth(520)
        self._auto_path = True
        self.project_name = ""
        self.project_path = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(_title("新建监测工程"))
        layout.addWidget(_hint("为工程命名并选择工程文件（.db）。工程数据保存在该文件中，输出的报表等产物默认保存在同一文件夹。"))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：XXX治理工程")
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择或输入工程文件路径（.db）")
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        path_wrap = QWidget()
        path_wrap.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)

        form.addRow("工程名称：", self.name_edit)
        form.addRow("工程文件：", path_wrap)
        layout.addLayout(form)

        tip = QFrame()
        tip.setObjectName("tipBox")
        tip_l = QVBoxLayout(tip)
        tip_l.setContentsMargins(12, 9, 12, 9)
        tip_l.addWidget(_hint("提示：工程文件用于持久化保存全部监测数据、异常标记与工程设置，可随时重新打开继续编辑和输出报表。"))
        layout.addWidget(tip)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("创建工程")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

        self.name_edit.textChanged.connect(self._on_name_changed)
        self.path_edit.textEdited.connect(self._on_path_edited)
        self._on_name_changed("")

    def _docs_dir(self) -> str:
        docs = os.path.join(os.path.expanduser("~"), "Documents")
        if not os.path.isdir(docs):
            docs = os.path.expanduser("~")
        return docs

    def _on_name_changed(self, text: str):
        if self._auto_path:
            base = _invalid_filename(text) if text.strip() else "未命名工程"
            self.path_edit.setText(os.path.join(self._docs_dir(), base + ".db"))
            self.path_edit.setCursorPosition(0)

    def _on_path_edited(self, _text: str):
        self._auto_path = False

    def _browse(self):
        start_dir = os.path.dirname(self.path_edit.text().strip()) or self._docs_dir()
        default = self.path_edit.text().strip()
        if not default:
            default = os.path.join(start_dir, _invalid_filename(self.name_edit.text() or "未命名工程") + ".db")
        path, _ = QFileDialog.getSaveFileName(self, "选择工程文件", default, "监测工程数据库 (*.db)")
        if path:
            if not path.lower().endswith(".db"):
                path += ".db"
            self.path_edit.setText(path)
            self._auto_path = False

    def _accept(self):
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "请输入工程名称。")
            self.name_edit.setFocus()
            return
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "提示", "请选择工程文件保存位置。")
            return
        if not path.lower().endswith(".db"):
            path += ".db"
        path = os.path.abspath(path)
        if os.path.exists(path):
            ret = QMessageBox.question(
                self, "覆盖确认",
                f"工程文件已存在：\n{path}\n\n覆盖后将清空原有内容并创建新工程，是否继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        parent = os.path.dirname(path)
        if parent and not os.path.isdir(parent):
            try:
                os.makedirs(parent, exist_ok=True)
            except Exception as exc:
                QMessageBox.critical(self, "无法创建目录", f"无法创建工程文件所在目录：\n{exc}")
                return
        self.project_name = name
        self.project_path = path
        self.accept()


class SettingsDialog(QDialog):
    FIELDS = [
        ("name", "工程名称", "显示在报表的“项目名称”中"),
        ("main_slide_angle", "主滑方向 α（°）", "填写主滑方向角度，例如 235；不填则不计算主滑方向位移与速率"),
        ("weather", "天气", "显示在报表右上角"),
        ("observer", "观测", "水平/竖向报表表头“观测”"),
        ("calculator", "计算", "水平位移报表表头“计算”"),
        ("recorder", "记录", "竖向位移报表表头“记录”"),
        ("checker", "校核", "报表表头“校核”"),
        ("leader", "监测负责人", "报表底部"),
        ("unit", "监测单位", "报表底部"),
    ]

    def __init__(self, parent, meta: Dict[str, str]):
        super().__init__(parent)
        self.setWindowTitle("工程设置")
        self.setMinimumWidth(520)
        self._meta = meta
        self.result_meta: Dict[str, str] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(_title("工程设置"))
        layout.addWidget(_hint("这些内容会写入监测报表的表头/页脚；修改工程名称不会改变工程文件名。"
                               "主滑方向用于水平位移投影：换算位移 = ΔX·cos(α) + ΔY·sin(α)，"
                               "未填写时无法计算水平位移的换算至主滑方向位移量和平均变化速率。"))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.edits: Dict[str, QLineEdit] = {}
        for key, label, placeholder in self.FIELDS:
            ed = QLineEdit(meta.get(key, ""))
            ed.setPlaceholderText(placeholder)
            self.edits[key] = ed
            form.addRow(label + "：", ed)
        self.policy_combo = QComboBox()
        self.policy_combo.addItem("延续上次（缺失时沿用最近一次有效值，本次位移为 0）", "carry")
        self.policy_combo.addItem("留空（该次不参与计算，报表对应行留空）", "blank")
        idx = self.policy_combo.findData(meta.get("missing_policy", "carry"))
        self.policy_combo.setCurrentIndex(max(0, idx))
        form.addRow("缺失数据处理：", self.policy_combo)
        layout.addLayout(form)

        tip = QFrame()
        tip.setObjectName("tipBox")
        tl = QVBoxLayout(tip)
        tl.setContentsMargins(12, 9, 12, 9)
        tl.addWidget(_hint("说明：缺失数据处理策略只影响缺失期的呈现方式（延续上次或留空）；点位中断后恢复观测的首期，"
                           "均以恢复后的首个观测值作为新初始值，累计位移保留中断前数值并继续累加。"
                           "策略改变后全部计算结果与报表将重新生成；已录入的原始数据不会被修改。"))
        layout.addWidget(tip)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("保存设置")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _accept(self):
        name = self.edits["name"].text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "工程名称不能为空。")
            return
        angle_raw = self.edits["main_slide_angle"].text().strip()
        if angle_raw:
            angle = parse_main_slide_angle(angle_raw)
            if angle is None or not (0.0 <= angle <= 360.0):
                QMessageBox.warning(
                    self, "主滑方向不合法",
                    "请输入 0～360 之间的数字作为主滑方向角度（单位：度），或留空表示不设置主滑方向。")
                return
            angle_txt = f"{angle:g}"
        else:
            angle_txt = ""
        data = {k: self.edits[k].text().strip() for k, _, _ in self.FIELDS}
        data["name"] = name
        data["main_slide_angle"] = angle_txt
        data["missing_policy"] = self.policy_combo.currentData()
        self.result_meta = data
        self.accept()


class ErrorListDialog(QDialog):
    def __init__(self, parent, title: str, intro: str, headers: List[str],
                 rows: List[Tuple[Any, ...]], width: int = 980, height: int = 480):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(width, height)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        layout.addWidget(_title(title))
        lab = QLabel(intro)
        lab.setWordWrap(True)
        layout.addWidget(lab)
        table = QTableWidget(len(rows), len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                item = QTableWidgetItem(str(val))
                item.setToolTip(str(val))
                table.setItem(r, c, item)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        for c, w in enumerate((140, 200, 110, 110, 230)):
            if c < len(headers):
                table.setColumnWidth(c, w)
        table.resizeColumnsToContents()
        if len(headers) > 1:
            table.setColumnWidth(len(headers) - 1, max(220, table.columnWidth(len(headers) - 1)))
        layout.addWidget(table, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        ok = QPushButton("关闭")
        ok.setObjectName("primaryBtn")
        ok.clicked.connect(self.accept)
        btns.addWidget(ok)
        layout.addLayout(btns)


def _fmt_cmp_value(v: Any) -> str:
    if v is None or v == "":
        return "（无值）"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        fv = float(v)
        s = str(fv)  # 最短往返表示，避免 3518447.9995 显示成 ...999499999
        if "e" in s.lower():
            s = f"{fv:.10f}".rstrip("0").rstrip(".")
        elif s.endswith(".0"):
            s = s[:-2]
        return s if s and s not in ("-0", "-0.0") else "0"
    return str(v)


class RoundConflictDialog(QDialog):
    """重复提交的期次存在字段差异时，让用户选择保留原本数据或覆盖写入。"""

    def __init__(self, parent, conflicts: List[Dict[str, Any]],
                 new_round_count: int = 0, identical_count: int = 0):
        super().__init__(parent)
        self.setWindowTitle("重复提交数据不一致")
        self.resize(820, 560)
        self.setMinimumSize(680, 440)
        self.choice: Optional[str] = None  # "keep" | "overwrite"
        self.conflicts = conflicts
        self.conflict_rounds = [int(c["round"]) for c in conflicts]
        self.detail_rows: List[Tuple[str, str, str, str, str]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(_title("以下重复期次的提交数据与已有数据不一致"))

        rounds_txt = "、".join(f"第{k}次" for k in self.conflict_rounds)
        intro = (
            f"检测到 {len(self.conflict_rounds)} 期重复提交且字段内容与已有数据不一致：{rounds_txt}。\n"
            "请选择处理方式（在您作出选择前，不会写入或覆盖任何数据）："
        )
        extras = []
        if new_round_count:
            extras.append(f"本次另有 {new_round_count} 期新增观测")
        if identical_count:
            extras.append(f"{identical_count} 期重复提交数据逐项比对完全一致（不会重复累加）")
        if extras:
            intro += "\n" + "；".join(extras) + "。"
        lab = QLabel(intro)
        lab.setWordWrap(True)
        layout.addWidget(lab)

        for c in conflicts:
            k = int(c["round"])
            for d in c.get("diffs", []):
                kind = d.get("kind")
                field = str(d.get("field", ""))
                if kind == "date":
                    item = "观测日期"
                elif kind == "h":
                    item = f"水平位移 {field}"
                elif kind == "v":
                    item = "竖向位移 H"
                else:
                    item = field
                point = d.get("point") or "—"
                self.detail_rows.append((
                    f"第{k}次", item, point,
                    _fmt_cmp_value(d.get("old")), _fmt_cmp_value(d.get("new")),
                ))

        table = QTableWidget(len(self.detail_rows), 5)
        table.setHorizontalHeaderLabels(["期次", "比对项", "点位", "原有数据", "本次提交数据"])
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        for r, row in enumerate(self.detail_rows):
            for c, val in enumerate(row):
                item = QTableWidgetItem(val)
                item.setToolTip(val)
                table.setItem(r, c, item)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        table.horizontalHeader().setStretchLastSection(True)
        for c, w in enumerate((88, 130, 84, 190)):
            table.setColumnWidth(c, w)
        layout.addWidget(table, 1)

        layout.addWidget(_hint(
            "保留原本数据：上述不一致期次保持工程原有数据不变，其余新增期次仍正常导入。\n"
            "将最新数据写入覆盖原本数据：仅用本次表格数据覆盖上述不一致期次，其他数据保持不变。"
        ))

        btns = QHBoxLayout()
        cancel = QPushButton("取消导入")
        cancel.clicked.connect(self.reject)
        keep = QPushButton("保留原本数据")
        keep.clicked.connect(self._choose_keep)
        overwrite = QPushButton("将最新数据写入覆盖原本数据")
        overwrite.setObjectName("primaryBtn")
        overwrite.clicked.connect(self._choose_overwrite)
        btns.addWidget(cancel)
        btns.addStretch(1)
        btns.addWidget(keep)
        btns.addWidget(overwrite)
        layout.addLayout(btns)

    def _choose_keep(self):
        self.choice = "keep"
        self.accept()

    def _choose_overwrite(self):
        self.choice = "overwrite"
        self.accept()


class MissingPolicyDialog(QDialog):
    def __init__(self, parent, items, current_policy: str = "carry"):
        super().__init__(parent)
        self.setWindowTitle("发现缺失观测")
        self.setMinimumWidth(560)
        self.policy = current_policy
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(_title("以下监测点存在观测缺失"))
        lines = items if isinstance(items, list) and (not items or isinstance(items[0], str)) else [x.message() for x in items]
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText("\n".join(lines))
        box.setFixedHeight(min(150, max(58, 24 * len(lines) + 22)))
        layout.addWidget(box)
        layout.addWidget(_hint("请选择缺失期的呈现方式（也可稍后在“工程设置”中修改）。"
                               "无论哪种方式，点位中断后恢复观测的首期均以恢复后的首个观测值作为新初始值，"
                               "累计位移保留中断前数值并继续累加："))
        rb1 = QRadioButton("延续上次：用最近一次有效值延续，本次位移为 0，累计位移保持不变")
        rb2 = QRadioButton("留空：该次不参与计算，报表对应行仅保留点号、其余留空")
        self.group = QButtonGroup(self)
        self.group.addButton(rb1, 0)
        self.group.addButton(rb2, 1)
        (rb2 if current_policy == "blank" else rb1).setChecked(True)
        layout.addWidget(rb1)
        layout.addWidget(rb2)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消导入")
        ok = QPushButton("确定并继续")
        ok.setObjectName("primaryBtn")
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _accept(self):
        self.policy = "blank" if self.group.checkedId() == 1 else "carry"
        self.accept()


class ManualInputDialog(QDialog):
    COL_NAME, COL_X, COL_Y, COL_H, COL_TIP = range(5)

    def __init__(self, parent, existing_points: List[str], next_round: int,
                 default_date: _dt.date, policy: str):
        super().__init__(parent)
        self.setWindowTitle(f"手动输入 — 第{next_round}次观测")
        self.resize(720, 560)
        self.existing_points = list(existing_points)
        self.next_round = next_round
        self._max_seq = max([point_seq(p) for p in existing_points], default=0)
        self.policy = policy
        self.rows_result: List[Dict[str, Any]] = []
        self.result_date: str = ""
        self._existing_missing: List[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)

        top = QHBoxLayout()
        top.addWidget(_title(f"第{next_round}次观测（新增一次观测）"))
        top.addStretch(1)
        top.addWidget(QLabel("观测日期："))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate(default_date.year, default_date.month, default_date.day))
        top.addWidget(self.date_edit)
        layout.addLayout(top)

        policy_txt = "延续上次" if policy == "carry" else "留空"
        layout.addWidget(_hint(
            f"填写各监测点本次的 X、Y 坐标（m）与竖向位移 H（m）。已有点位留空表示本次缺失，"
            f"计算时按当前策略“{policy_txt}”处理；新增点首次观测值将作为其初始值。"
        ))

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["点号", "X 坐标", "Y 坐标", "H（竖向位移）", "说明"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setColumnWidth(0, 78)
        self.table.setColumnWidth(1, 132)
        self.table.setColumnWidth(2, 132)
        self.table.setColumnWidth(3, 172)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setDefaultSectionSize(30)
        layout.addWidget(self.table, 1)

        for pt in self.existing_points:
            self._append_row(pt, "existing")

        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("新增点数量："))
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 50)
        self.count_spin.setValue(1)
        self.count_spin.setFixedWidth(64)
        ctrl.addWidget(self.count_spin)
        add_btn = QPushButton("添加监测点")
        add_btn.clicked.connect(self._add_new_rows)
        ctrl.addWidget(add_btn)
        del_btn = QPushButton("删除选中新增点")
        del_btn.clicked.connect(self._delete_selected_new)
        ctrl.addWidget(del_btn)
        ctrl.addStretch(1)
        layout.addLayout(ctrl)

        btns = QHBoxLayout()
        btns.addWidget(_hint("提示：手动录入同样执行严格校验：只允许非负数字与小数点，不能含字母、正负号或空格。"))
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("保存本次观测")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _attached_names(self) -> set:
        names = set(self.existing_points)
        for r in range(self.table.rowCount()):
            it = self.table.item(r, self.COL_NAME)
            if it:
                names.add(it.text())
        return names

    def _alloc_name(self) -> str:
        used = self._attached_names()
        while True:
            self._max_seq += 1
            name = f"JC{self._max_seq}"
            if name not in used:
                return name

    def _append_row(self, point: str, kind: str):
        r = self.table.rowCount()
        self.table.insertRow(r)
        name_item = QTableWidgetItem(point)
        name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
        name_item.setData(Qt.UserRole, kind)
        name_item.setTextAlignment(Qt.AlignCenter)
        self.table.setItem(r, self.COL_NAME, name_item)
        for c in (self.COL_X, self.COL_Y, self.COL_H):
            it = QTableWidgetItem("")
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(r, c, it)
        tip = QTableWidgetItem("已有点位（可留空）" if kind == "existing" else "新增点（首次观测作为初始值）")
        tip.setFlags(tip.flags() & ~Qt.ItemIsEditable)
        tip.setForeground(Qt.gray)
        self.table.setItem(r, self.COL_TIP, tip)

    def _add_new_rows(self):
        n = self.count_spin.value()
        for _ in range(n):
            self._append_row(self._alloc_name(), "new")
        self.table.scrollToBottom()

    def _delete_selected_new(self):
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            it = self.table.item(r, self.COL_NAME)
            if it is not None and it.data(Qt.UserRole) == "new":
                self.table.removeRow(r)

    def _accept(self):
        errors: List[Tuple[str, str, str, str]] = []
        rows: List[Dict[str, Any]] = []
        existing_missing: List[str] = []
        any_value = False
        for r in range(self.table.rowCount()):
            name = self.table.item(r, self.COL_NAME).text()
            kind = self.table.item(r, self.COL_NAME).data(Qt.UserRole)
            raw = {
                "x": self.table.item(r, self.COL_X).text() if self.table.item(r, self.COL_X) else "",
                "y": self.table.item(r, self.COL_Y).text() if self.table.item(r, self.COL_Y) else "",
                "h": self.table.item(r, self.COL_H).text() if self.table.item(r, self.COL_H) else "",
            }
            parsed: Dict[str, Optional[float]] = {}
            local_err = False
            for key in ("x", "y", "h"):
                val, err, _chars = validate_number_cell(raw[key])
                if err:
                    errors.append((name, key.upper(), raw[key], err))
                    local_err = True
                parsed[key] = val
            blank = raw["x"] == "" and raw["y"] == "" and raw["h"] == ""
            if not local_err:
                if (parsed["x"] is None) != (parsed["y"] is None):
                    missing = "Y" if parsed["x"] is not None else "X"
                    errors.append((name, "X/Y", f"X={raw['x'] or '空'}, Y={raw['y'] or '空'}",
                                   f"坐标不完整：缺少 {missing}（X、Y 必须同时填写）"))
                elif blank and kind == "new":
                    errors.append((name, "整行", "", "新增点位未填写任何数据，请填写或删除该行"))
            if local_err:
                continue
            if blank:
                if kind == "existing":
                    existing_missing.append(name)
                continue
            if parsed["x"] is not None and parsed["y"] is not None:
                any_value = True
            if parsed["h"] is not None:
                any_value = True
            rows.append({"point": name, "x": parsed["x"], "y": parsed["y"], "h": parsed["h"]})

        if errors:
            dlg = ErrorListDialog(
                self, "输入数据不合法",
                "以下输入存在不合法字符、格式错误或字段不完整，请修正后重新保存：",
                ["点位", "字段", "输入内容", "问题"], errors, width=720, height=360)
            dlg.exec_()
            return
        if not any_value:
            QMessageBox.warning(self, "提示", "本次观测未输入任何有效数据。")
            return
        if existing_missing:
            pol_txt = "延续上次" if self.policy == "carry" else "留空"
            ret = QMessageBox.question(
                self, "确认缺失",
                f"以下已监测点位本次未填写：\n{'、'.join(existing_missing)}\n\n"
                f"将视为第{self.next_round}次观测缺失，并按当前策略“{pol_txt}”参与计算。是否继续？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        self.rows_result = rows
        self.result_date = self.date_edit.date().toString("yyyy-MM-dd")
        self._existing_missing = existing_missing
        self.accept()


class ExportDialog(QDialog):
    def __init__(self, parent, project_name: str, project_dir: str, max_round: int,
                 available_h, available_v):
        super().__init__(parent)
        self.setWindowTitle("输出监测报表")
        self.setMinimumWidth(600)
        self.project_dir = project_dir
        self.max_round = max_round
        self.available = set(available_h) | set(available_v)
        self.result_range: Tuple[int, int] = (1, max_round)
        self.result_path = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(11)
        layout.addWidget(_title("输出监测报表"))
        layout.addWidget(_hint(
            "报表输出为一个 Excel 文件，包含“水平位移监测报表”（A4 横向）与“竖向位移监测报表”（A4 纵向）两个工作表；"
            "每期观测独立成表并分页，每期均打印初始值与累计位移。"
        ))

        grp = QGroupBox("输出范围")
        gl = QVBoxLayout(grp)
        gl.setSpacing(8)
        self.rb_all = QRadioButton(f"全部已有观测（第 1 次 ～ 第 {max_round} 次）")
        self.rb_custom = QRadioButton("自定义范围：")
        self.rb_all.setChecked(True)
        row = QHBoxLayout()
        row.addWidget(self.rb_custom)
        row.addWidget(QLabel("第"))
        self.start_spin = QSpinBox()
        self.start_spin.setRange(1, max(1, max_round))
        self.start_spin.setValue(1)
        row.addWidget(self.start_spin)
        row.addWidget(QLabel("次  到  第"))
        self.end_spin = QSpinBox()
        self.end_spin.setRange(1, max(1, max_round))
        self.end_spin.setValue(max(1, max_round))
        row.addWidget(self.end_spin)
        row.addWidget(QLabel("次"))
        row.addStretch(1)
        gl.addWidget(self.rb_all)
        gl.addLayout(row)
        gl.addWidget(_hint("自定义范围时，仅输出所选期次的独立报表；每期“累计位移”仍从该点当时的初始值起算。"))
        layout.addWidget(grp)

        grp2 = QGroupBox("输出文件")
        form = QFormLayout(grp2)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        default_name = _invalid_filename(project_name) + "_监测报表.xlsx"
        default_path = os.path.join(project_dir, default_name)
        self.path_edit = QLineEdit(default_path)
        self.path_edit.setCursorPosition(0)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        prow = QHBoxLayout()
        prow.setSpacing(6)
        prow.addWidget(self.path_edit, 1)
        prow.addWidget(browse)
        pw = QWidget()
        pw.setLayout(prow)
        prow.setContentsMargins(0, 0, 0, 0)
        form.addRow("保存为：", pw)
        layout.addWidget(grp2)

        self._sync_enabled()
        self.rb_all.toggled.connect(self._sync_enabled)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("生成报表")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _sync_enabled(self):
        custom = self.rb_custom.isChecked()
        self.start_spin.setEnabled(custom)
        self.end_spin.setEnabled(custom)

    def _browse(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "保存监测报表", self.path_edit.text().strip() or self.project_dir,
            "Excel 工作簿 (*.xlsx)")
        if path:
            if not path.lower().endswith(".xlsx"):
                path += ".xlsx"
            self.path_edit.setText(path)
            self.path_edit.setCursorPosition(0)

    def _accept(self):
        if self.rb_custom.isChecked():
            start = self.start_spin.value()
            end = self.end_spin.value()
            if start > end:
                QMessageBox.warning(self, "范围有误", "起始期次不能大于结束期次。")
                return
        else:
            start, end = 1, self.max_round
        if not any(k in self.available for k in range(start, end + 1)):
            QMessageBox.warning(self, "范围无数据", "所选期次范围内没有任何监测数据，请调整范围。")
            return
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "提示", "请选择报表保存路径。")
            return
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        path = os.path.abspath(path)
        if os.path.exists(path):
            ret = QMessageBox.question(
                self, "覆盖确认", f"文件已存在：\n{path}\n\n是否覆盖？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        parent = os.path.dirname(path)
        if parent and not os.path.isdir(parent):
            try:
                os.makedirs(parent, exist_ok=True)
            except Exception as exc:
                QMessageBox.critical(self, "无法创建目录", f"无法创建输出目录：\n{exc}")
                return
        self.result_range = (start, end)
        self.result_path = path
        self.accept()


class ChartExportDialog(QDialog):
    """输出变化曲线图：自定义图名（与图片标题同步）及保存路径。"""

    IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp")

    def __init__(self, parent, default_title: str, project_dir: str,
                 project_name: str = "", kind: str = "H"):
        super().__init__(parent)
        self.setWindowTitle("输出变化曲线图")
        self.setMinimumWidth(600)
        self._project_dir = project_dir or "."
        self._project_name = (project_name or "").strip()
        self._auto_path = True
        self.result_title = ""
        self.result_path = ""
        kind_label = "水平位移" if kind == "H" else "竖向位移"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(11)
        layout.addWidget(_title("输出变化曲线图"))
        layout.addWidget(_hint(
            f"将当前勾选的监测点{kind_label}变化曲线输出为图片文件；"
            "图名可自定义，图片顶部标题会与所填图名保持一致。"))

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(10)
        self.title_edit = QLineEdit(default_title)
        self.title_edit.setPlaceholderText("请输入曲线图图名")
        form.addRow("图名：", self.title_edit)

        default_path = os.path.join(self._project_dir, self._default_filename(default_title))
        self.path_edit = QLineEdit(default_path)
        self.path_edit.setCursorPosition(0)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        prow = QHBoxLayout()
        prow.setSpacing(6)
        prow.addWidget(self.path_edit, 1)
        prow.addWidget(browse)
        pw = QWidget()
        pw.setLayout(prow)
        prow.setContentsMargins(0, 0, 0, 0)
        form.addRow("保存为：", pw)
        layout.addLayout(form)

        layout.addWidget(_hint("支持 PNG、JPG、BMP 图片格式；默认保存到工程文件所在目录。"))
        self.title_edit.textEdited.connect(self._on_title_edited)
        self.path_edit.textEdited.connect(self._on_path_edited)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("输出曲线图")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _default_filename(self, title: str) -> str:
        title = (title or "").strip() or "变化曲线图"
        name = f"{self._project_name}_{title}" if self._project_name else title
        return _invalid_filename(name) + ".png"

    def _on_title_edited(self, text: str):
        if not self._auto_path:
            return
        self.path_edit.setText(os.path.join(self._project_dir, self._default_filename(text)))
        self.path_edit.setCursorPosition(0)

    def _on_path_edited(self, _text: str):
        self._auto_path = False

    def _browse(self):
        path, _flt = QFileDialog.getSaveFileName(
            self, "保存变化曲线图", self.path_edit.text().strip() or self._project_dir,
            "PNG 图片 (*.png);;JPEG 图片 (*.jpg *.jpeg);;BMP 图片 (*.bmp)")
        if path:
            self._auto_path = False
            if os.path.splitext(path)[1].lower() not in self.IMAGE_EXTS:
                path += ".png"
            self.path_edit.setText(path)
            self.path_edit.setCursorPosition(0)

    def _accept(self):
        title = self.title_edit.text().strip()
        if not title:
            QMessageBox.warning(self, "提示", "请输入曲线图图名。")
            return
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "提示", "请选择曲线图保存路径。")
            return
        ext = os.path.splitext(path)[1].lower()
        if ext not in self.IMAGE_EXTS:
            path += ".png"
        path = os.path.abspath(path)
        if os.path.exists(path):
            ret = QMessageBox.question(
                self, "覆盖确认", f"文件已存在：\n{path}\n\n是否覆盖？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return
        parent_dir = os.path.dirname(path)
        if parent_dir and not os.path.isdir(parent_dir):
            try:
                os.makedirs(parent_dir, exist_ok=True)
            except Exception as exc:
                QMessageBox.critical(self, "无法创建目录", f"无法创建输出目录：\n{exc}")
                return
        self.result_title = title
        self.result_path = path
        self.accept()


class PointComboForm(QWidget):
    """组合编辑表单：名称、备注与监测点勾选（新增弹窗与组合管理弹窗共用）。"""

    def __init__(self, parent, points: List[str]):
        super().__init__(parent)
        self.points = sorted({str(p).strip() for p in (points or []) if str(p).strip()},
                             key=point_seq)
        self.boxes: Dict[str, QCheckBox] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(9)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：组合（1）")
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("可选：填写组合备注，鼠标悬停组合名称时显示")
        form.addRow("组合名称：", self.name_edit)
        form.addRow("备注：", self.note_edit)
        layout.addLayout(form)

        head = QHBoxLayout()
        head.addWidget(QLabel("选择该组合包含的监测点："))
        head.addStretch(1)
        sel_all = QPushButton("全选")
        sel_none = QPushButton("清空")
        sel_all.clicked.connect(self._select_all)
        sel_none.clicked.connect(self._clear_all)
        head.addWidget(sel_all)
        head.addWidget(sel_none)
        layout.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setMinimumHeight(150)
        self.scroll.setFrameShape(QFrame.StyledPanel)
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(7)
        cols = 3 if len(self.points) > 4 else 2
        for i, pt in enumerate(self.points):
            cb = QCheckBox(pt)
            cb.stateChanged.connect(lambda _s: self._update_count())
            grid.addWidget(cb, i // cols, i % cols)
            self.boxes[pt] = cb
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        grid.setRowStretch(grid.rowCount() + 1, 1)
        self.scroll.setWidget(host)
        layout.addWidget(self.scroll, 1)

        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        layout.addWidget(self.count_label)
        self._update_count()

    def selected_points(self) -> List[str]:
        return sorted([pt for pt, cb in self.boxes.items() if cb.isChecked()], key=point_seq)

    def _update_count(self):
        self.count_label.setText(f"已选 {len(self.selected_points())} 个监测点")

    def _select_all(self):
        for cb in self.boxes.values():
            cb.blockSignals(True)
            cb.setChecked(True)
            cb.blockSignals(False)
        self._update_count()

    def _clear_all(self):
        for cb in self.boxes.values():
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        self._update_count()

    def load_values(self, name: str = "", note: str = "", points=None):
        self.name_edit.setText(name or "")
        self.note_edit.setText(note or "")
        wanted = set(points or [])
        for pt, cb in self.boxes.items():
            cb.blockSignals(True)
            cb.setChecked(pt in wanted)
            cb.blockSignals(False)
        self._update_count()

    def clear_values(self):
        self.load_values("", "", [])

    def validate(self, taken_names=None):
        """校验并返回 (名称, 备注, 点位列表)；不通过时弹窗提示并返回 None。"""
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "请输入组合名称。")
            return None
        if name in set(taken_names or []):
            QMessageBox.warning(self, "提示", f"已存在同名组合“{name}”，请更换组合名称。")
            return None
        pts = self.selected_points()
        if not pts:
            QMessageBox.warning(self, "提示", "请至少选择一个监测点。")
            return None
        return name, self.note_edit.text().strip(), pts


class PointComboDialog(QDialog):
    """新建工程专属 JC 点组合：填写名称、备注并勾选监测点。"""

    def __init__(self, parent, points: List[str], existing_names=None):
        super().__init__(parent)
        self.setWindowTitle("JC点自组合")
        self.setMinimumSize(540, 500)
        self.points = sorted({str(p).strip() for p in (points or []) if str(p).strip()},
                             key=point_seq)
        self.existing_names = set(existing_names or [])
        self.result_name = ""
        self.result_note = ""
        self.result_points: List[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(11)
        layout.addWidget(_title("JC点自组合"))
        layout.addWidget(_hint(
            "组合仅保存在当前工程，重新打开工程后仍保留；水平位移变化曲线与竖向位移变化曲线共用同一套组合。"))
        self.form = PointComboForm(self, self.points)
        self.name_edit = self.form.name_edit
        self.note_edit = self.form.note_edit
        self.boxes = self.form.boxes
        self.count_label = self.form.count_label
        self.scroll = self.form.scroll
        layout.addWidget(self.form, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("保存组合")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def selected_points(self) -> List[str]:
        return self.form.selected_points()

    def _update_count(self):
        self.form._update_count()

    def _select_all(self):
        self.form._select_all()

    def _clear_all(self):
        self.form._clear_all()

    def _accept(self):
        res = self.form.validate(self.existing_names)
        if not res:
            return
        self.result_name, self.result_note, self.result_points = res
        self.accept()


class PointComboManagerDialog(QDialog):
    """管理已有组合 / 新增组合（二级页签切换）。"""

    combosChanged = pyqtSignal()

    def __init__(self, parent, db, points: List[str]):
        super().__init__(parent)
        self.db = db
        self.points = sorted({str(p).strip() for p in (points or []) if str(p).strip()},
                             key=point_seq)
        self.combos: List[Dict[str, Any]] = []
        self.selected_combo_id: Optional[int] = None
        self.added_combo_id: Optional[int] = None
        self.last_message = ""
        self.setWindowTitle("JC点自组合")
        self.setMinimumSize(640, 640)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)
        root.addWidget(_title("JC点自组合"))
        root.addWidget(_hint(
            "组合仅保存在当前工程，重新打开工程后仍保留；水平位移变化曲线与竖向位移变化曲线共用同一套组合。"))

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabBar(AppTabBar(self.tabs, pad_h=22, min_w=128, min_h=38))
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.tabBar().setExpanding(False)
        self.manage_tab = self._build_manage_tab()
        self.add_tab = self._build_add_tab()
        self.tabs.addTab(self.manage_tab, "管理已有组合")
        self.tabs.addTab(self.add_tab, "新增组合")
        self.tabs.setCurrentIndex(0)
        root.addWidget(self.tabs, 1)
        self._reload_combos()

    def _build_manage_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 10, 2, 4)
        layout.setSpacing(8)
        layout.addWidget(_hint("选择已有组合后，可重新组合点位、重命名、修改备注或删除。"))
        self.combo_list = QListWidget()
        self.combo_list.setFixedHeight(98)
        self.combo_list.currentRowChanged.connect(self._on_list_selected)
        layout.addWidget(self.combo_list)
        self.empty_label = QLabel("尚未创建组合，请切换到“新增组合”创建第一个组合。")
        self.empty_label.setObjectName("muted")
        layout.addWidget(self.empty_label)
        self.edit_form = PointComboForm(self, self.points)
        layout.addWidget(self.edit_form, 1)
        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        layout.addWidget(self.status_label)

        btns = QHBoxLayout()
        self.delete_btn = QPushButton("删除组合")
        self.delete_btn.setObjectName("dangerBtn")
        self.delete_btn.clicked.connect(self.delete_selected)
        self.save_edit_btn = QPushButton("保存修改")
        self.save_edit_btn.setObjectName("primaryBtn")
        self.save_edit_btn.clicked.connect(self.save_edit)
        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.reject)
        btns.addWidget(self.delete_btn)
        btns.addStretch(1)
        btns.addWidget(self.save_edit_btn)
        btns.addWidget(self.close_btn)
        layout.addLayout(btns)
        return page

    def _build_add_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 10, 2, 4)
        layout.setSpacing(8)
        layout.addWidget(_hint(
            "填写组合名称、备注并勾选当前工程已导入/检测到的监测点，保存后即加入下拉菜单。"))
        self.add_form = PointComboForm(self, self.points)
        layout.addWidget(self.add_form, 1)
        self.add_status_label = QLabel("")
        self.add_status_label.setObjectName("muted")
        layout.addWidget(self.add_status_label)

        btns = QHBoxLayout()
        self.add_cancel_btn = QPushButton("取消")
        self.add_cancel_btn.clicked.connect(self.reject)
        self.save_add_btn = QPushButton("保存组合")
        self.save_add_btn.setObjectName("primaryBtn")
        self.save_add_btn.setDefault(True)
        self.save_add_btn.clicked.connect(self.save_add)
        btns.addStretch(1)
        btns.addWidget(self.add_cancel_btn)
        btns.addWidget(self.save_add_btn)
        layout.addLayout(btns)
        return page

    # ------------------------------------------------------------ manage
    def _find_combo(self, combo_id: Optional[int]) -> Optional[Dict[str, Any]]:
        if combo_id is None:
            return None
        for c in self.combos:
            if int(c["id"]) == int(combo_id):
                return c
        return None

    def _reload_combos(self, select_id: Optional[int] = None):
        keep = int(select_id) if select_id is not None else self.selected_combo_id
        try:
            self.combos = self.db.list_point_combos()
        except Exception:
            self.combos = []
        self.combo_list.blockSignals(True)
        self.combo_list.clear()
        row = 0
        for i, c in enumerate(self.combos):
            item = QListWidgetItem(c["name"])
            item.setData(Qt.UserRole, int(c["id"]))
            tips = []
            if c.get("note"):
                tips.append(f"备注：{c['note']}")
            tips.append("点位：" + ("、".join(c["points"]) if c["points"] else "（无）"))
            item.setToolTip("\n".join(tips))
            self.combo_list.addItem(item)
            if keep is not None and int(c["id"]) == int(keep):
                row = i
        if self.combos:
            self.combo_list.setCurrentRow(row)
        else:
            self.combo_list.setCurrentRow(-1)
        self.combo_list.blockSignals(False)
        self.empty_label.setVisible(not bool(self.combos))
        self._on_list_selected()

    def _on_list_selected(self, _row: Optional[int] = None):
        row = self.combo_list.currentRow()
        combo = None
        if row >= 0:
            item = self.combo_list.item(row)
            if item is not None:
                combo = self._find_combo(item.data(Qt.UserRole))
        if combo is None:
            self.selected_combo_id = None
            self.edit_form.clear_values()
            self.edit_form.setEnabled(False)
            self.save_edit_btn.setEnabled(False)
            self.delete_btn.setEnabled(False)
            return
        self.selected_combo_id = int(combo["id"])
        self.edit_form.load_values(combo["name"], combo.get("note", ""), combo["points"])
        self.edit_form.setEnabled(True)
        self.save_edit_btn.setEnabled(True)
        self.delete_btn.setEnabled(True)

    def save_edit(self):
        if self.selected_combo_id is None:
            return
        cid = int(self.selected_combo_id)
        others = {c["name"] for c in self.combos if int(c["id"]) != cid}
        res = self.edit_form.validate(others)
        if not res:
            return
        name, note, pts = res
        try:
            self.db.update_point_combo(cid, name, note, pts)
        except ProjectError as exc:
            QMessageBox.warning(self, "无法保存组合", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "无法保存组合", f"保存组合失败：\n{exc}")
            return
        self.last_message = f"已保存组合修改：{name}"
        self._reload_combos(select_id=cid)
        self.status_label.setText(self.last_message)
        self.combosChanged.emit()

    def delete_selected(self):
        if self.selected_combo_id is None:
            return
        combo = self._find_combo(self.selected_combo_id)
        if combo is None:
            return
        name = combo["name"]
        ret = QMessageBox.question(
            self, "删除组合",
            f"确定删除组合“{name}”吗？\n删除后该组合将从水平/竖向变化曲线下拉菜单中移除，其他工程数据不受影响。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret != QMessageBox.Yes:
            return
        cid = int(self.selected_combo_id)
        try:
            self.db.delete_point_combo(cid)
        except Exception as exc:
            QMessageBox.warning(self, "删除失败", f"删除组合失败：\n{exc}")
            return
        self.last_message = f"已删除组合：{name}"
        self.selected_combo_id = None
        self._reload_combos()
        self.status_label.setText(self.last_message)
        self.combosChanged.emit()

    # --------------------------------------------------------------- add
    def save_add(self):
        res = self.add_form.validate({c["name"] for c in self.combos})
        if not res:
            return
        name, note, pts = res
        try:
            cid = self.db.add_point_combo(name, note, pts)
        except ProjectError as exc:
            QMessageBox.warning(self, "无法保存组合", str(exc))
            return
        except Exception as exc:
            QMessageBox.warning(self, "无法保存组合", f"保存组合失败：\n{exc}")
            return
        self.added_combo_id = int(cid)
        self.last_message = f"已新增组合：{name}（{len(pts)} 个监测点）"
        self._reload_combos(select_id=cid)
        self.combosChanged.emit()
        self.accept()


class AnomalyNoteDialog(QDialog):
    def __init__(self, parent, heading: str, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle("标记异常")
        self.setMinimumWidth(420)
        self.note = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        layout.addWidget(_title(heading))
        layout.addWidget(_hint("异常标记仅用于人工核对留痕，不会修改任何计算结果；备注会出现在报表对应期的“说明”中。"))
        self.edit = QLineEdit(note)
        self.edit.setPlaceholderText("可选：填写异常说明，例如“疑似点位扰动，待复测”")
        layout.addWidget(self.edit)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        ok = QPushButton("确定标记")
        ok.setObjectName("primaryBtn")
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _accept(self):
        self.note = self.edit.text().strip()
        self.accept()


class ReportDoneDialog(QDialog):
    def __init__(self, parent, path: str, info: str):
        super().__init__(parent)
        self.setWindowTitle("报表生成完成")
        self.setMinimumWidth(560)
        self.path = path
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(_title("监测报表已生成"))
        lab = QLabel(info)
        lab.setWordWrap(True)
        layout.addWidget(lab)
        path_lab = QLabel(path)
        path_lab.setWordWrap(True)
        path_lab.setObjectName("muted")
        layout.addWidget(path_lab)
        btns = QHBoxLayout()
        open_file = QPushButton("打开报表")
        open_file.setObjectName("primaryBtn")
        open_dir = QPushButton("打开所在文件夹")
        close = QPushButton("关闭")
        open_file.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.path)))
        open_dir.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.path))))
        close.clicked.connect(self.accept)
        btns.addWidget(open_file)
        btns.addWidget(open_dir)
        btns.addStretch(1)
        btns.addWidget(close)
        layout.addLayout(btns)

# -*- coding: utf-8 -*-
"""主窗口、工程管理入口与整体交互流程。"""
from __future__ import annotations

import datetime as _dt
import os
import traceback
from typing import List, Optional

from PyQt5.QtCore import QSettings, Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.calculator import CalcEngine
from core.db import ProjectDB
from core.importer import (
    missing_items,
    new_point_messages,
    parse_workbook,
)
from core.report_writer import generate_report
from ui.dialogs import (
    ErrorListDialog,
    ManualInputDialog,
    MissingPolicyDialog,
    NewProjectDialog,
    ReportDoneDialog,
    RoundConflictDialog,
    SettingsDialog,
)
from ui.chart_page import ChartPage
from ui.pages import CalcPage, DataPage, ExportPage, OverviewPage
from ui.widgets import AppTabBar


class ProjectHubDialog(QDialog):
    """启动页：新建/打开监测工程、最近工程列表。"""

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.setWindowTitle("检测报表生成 — 监测工程管理")
        self.setMinimumSize(620, 460)
        self._recent: List[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(12)

        title = QLabel("检测报表生成")
        title.setStyleSheet("font-size: 18pt; font-weight: 700; color: #12325c;")
        root.addWidget(title)
        sub = QLabel("地灾监测数据管理 · 自动计算 · 水平/竖向位移监测报表输出")
        sub.setObjectName("muted")
        root.addWidget(sub)

        recent_head = QLabel("最近工程")
        recent_head.setObjectName("sectionTitle")
        root.addWidget(recent_head)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._open_selected)
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        new_btn = QPushButton("新建监测工程")
        new_btn.setObjectName("primaryBtn")
        new_btn.clicked.connect(self.controller.action_new_project)
        open_btn = QPushButton("打开工程文件…")
        open_btn.clicked.connect(self.controller.action_open_project)
        remove_btn = QPushButton("移除记录")
        remove_btn.clicked.connect(self._remove_selected)
        row.addWidget(new_btn)
        row.addWidget(open_btn)
        row.addWidget(remove_btn)
        row.addStretch(1)
        quit_btn = QPushButton("退出")
        quit_btn.clicked.connect(self.reject)
        row.addWidget(quit_btn)
        root.addLayout(row)

        tip = QLabel("工程数据保存在 .db 工程文件中；创建工程后，所有输入、修改与异常标记都会自动持久化。")
        tip.setObjectName("muted")
        tip.setWordWrap(True)
        root.addWidget(tip)

    def refresh(self):
        self._recent = self.controller.recent_paths()
        self.list.clear()
        if not self._recent:
            item = QListWidgetItem("暂无最近工程，请点击“新建监测工程”开始。")
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
            return
        for path in self._recent:
            name = os.path.basename(path)
            try:
                db = ProjectDB.open(path)
                name = db.get_meta().get("name", name) or name
                db.close()
            except Exception:
                pass
            it = QListWidgetItem(f"{name}\n{path}")
            it.setData(Qt.UserRole, path)
            it.setToolTip(path)
            self.list.addItem(it)

    def _selected_path(self) -> Optional[str]:
        it = self.list.currentItem()
        if it is None:
            return None
        path = it.data(Qt.UserRole)
        return str(path) if path else None

    def _open_selected(self, item: QListWidgetItem = None):
        path = item.data(Qt.UserRole) if item is not None else self._selected_path()
        if path:
            self.controller.open_project_path(str(path))

    def _remove_selected(self):
        path = self._selected_path()
        if not path:
            return
        self.controller.remove_recent(path)
        self.refresh()


class AppController:
    def __init__(self):
        self.settings = QSettings("JCReportTool", "检测报表生成")
        self.hub = ProjectHubDialog(self)
        self.windows: List["MainWindow"] = []

    # ------------------------------------------------------------ recent
    def recent_paths(self) -> List[str]:
        raw = self.settings.value("recentPaths", [])
        if isinstance(raw, str):
            raw = [raw]
        if not isinstance(raw, list):
            raw = []
        result = []
        for p in raw:
            p = str(p)
            if p and os.path.isfile(p) and p not in result:
                result.append(p)
        return result[:8]

    def _add_recent(self, path: str):
        path = os.path.abspath(path)
        items = [path] + [p for p in self.recent_paths() if os.path.abspath(p) != path]
        self.settings.setValue("recentPaths", items[:8])

    def remove_recent(self, path: str):
        items = [p for p in self.recent_paths() if os.path.abspath(p) != os.path.abspath(path)]
        self.settings.setValue("recentPaths", items)

    # ------------------------------------------------------------ actions
    def start(self):
        self.hub.refresh()
        self.hub.show()

    def action_new_project(self):
        dlg = NewProjectDialog(self.hub)
        if dlg.exec_() != QDialog.Accepted:
            return
        try:
            db = ProjectDB.create(dlg.project_path, dlg.project_name)
            db.close()
        except Exception as exc:
            QMessageBox.critical(self.hub, "创建失败", f"创建监测工程失败：\n{exc}")
            return
        self._add_recent(dlg.project_path)
        self.open_project_window(dlg.project_path)

    def action_open_project(self):
        start_dir = os.path.dirname(self.recent_paths()[0]) if self.recent_paths() else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self.hub, "打开监测工程", start_dir, "监测工程数据库 (*.db)")
        if path:
            self.open_project_path(path)

    def open_project_path(self, path: str):
        try:
            db = ProjectDB.open(path)
            db.close()
        except Exception as exc:
            QMessageBox.critical(self.hub, "无法打开工程", str(exc))
            return
        self._add_recent(path)
        self.open_project_window(path)

    def open_project_window(self, path: str):
        try:
            win = MainWindow(path, self)
        except Exception as exc:
            QMessageBox.critical(self.hub, "打开失败", f"打开监测工程失败：\n{exc}")
            return
        self.windows.append(win)
        self.hub.hide()
        win.show()

    def on_window_closed(self, win: "MainWindow"):
        if win in self.windows:
            self.windows.remove(win)
        self.hub.refresh()
        self.hub.show()


class MainWindow(QMainWindow):
    def __init__(self, db_path: str, controller: AppController):
        super().__init__()
        self.controller = controller
        self.db = ProjectDB.open(db_path)
        self.meta = self.db.get_meta()
        self.project_dir = os.path.dirname(self.db.path)
        self.engine = CalcEngine(self.db)
        self.setWindowTitle(f"{self.meta.get('name', '监测工程')} - 检测报表生成")
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- 顶部栏（左上角：数据输入）
        header = QFrame()
        header.setObjectName("headerBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 10, 20, 10)
        hl.setSpacing(12)

        self.data_btn = QToolButton()
        self.data_btn.setObjectName("dataInputBtn")
        self.data_btn.setText("数据输入  ▾")
        self.data_btn.setPopupMode(QToolButton.InstantPopup)
        self.data_btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
        menu = QMenu(self.data_btn)
        act_manual = menu.addAction("手动输入（新增一次观测）…")
        act_import = menu.addAction("输入表格（从 Excel 导入）…")
        act_manual.triggered.connect(self.action_manual_input)
        act_import.triggered.connect(self.action_import_table)
        self.data_btn.setMenu(menu)
        hl.addWidget(self.data_btn)

        self.settings_btn = QPushButton("工程设置")
        self.settings_btn.clicked.connect(self.open_settings)
        hl.addWidget(self.settings_btn)
        hl.addStretch(1)

        right = QVBoxLayout()
        right.setSpacing(0)
        self.project_label = QLabel(self.meta.get("name", ""))
        self.project_label.setObjectName("projectName")
        self.project_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.path_label = QLabel(self.db.path)
        self.path_label.setObjectName("muted")
        self.path_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        right.addWidget(self.project_label)
        right.addWidget(self.path_label)
        hl.addLayout(right)
        root.addWidget(header)

        # ---------------- 页面
        body = QWidget()
        body.setObjectName("pageRoot")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(14, 4, 14, 8)
        bl.setSpacing(0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabBar(AppTabBar(self.tabs))
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.tabBar().setExpanding(False)
        self.overview_page = OverviewPage(self)
        self.data_page = DataPage(self)
        self.calc_page = CalcPage(self)
        self.chart_page = ChartPage(self)
        self.export_page = ExportPage(self)
        self.tabs.addTab(self.overview_page, "工程概览")
        self.tabs.addTab(self.data_page, "数据汇总")
        self.tabs.addTab(self.calc_page, "计算核对")
        self.tabs.addTab(self.chart_page, "变化曲线图")
        self.tabs.addTab(self.export_page, "报表输出")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        bl.addWidget(self.tabs, 1)
        root.addWidget(body, 1)

        self.statusBar().showMessage("就绪")
        self._refresh_all_pages()

    # ------------------------------------------------------------ helpers
    def _update_header(self):
        self.meta = self.db.get_meta()
        self.project_label.setText(self.meta.get("name", ""))
        self.path_label.setText(self.db.path)
        self.setWindowTitle(f"{self.meta.get('name', '监测工程')} - 检测报表生成")

    def _refresh_all_pages(self):
        self._update_header()
        self.overview_page.refresh()
        self.data_page.refresh()
        self.calc_page.refresh(preserve=False)
        self.chart_page.refresh(preserve=True)
        self.export_page.refresh()

    def _on_tab_changed(self, index: int):
        if index == 0:
            self.overview_page.refresh()
        elif index == 2 and self.calc_page.dirty:
            self.calc_page.refresh(preserve=True)
        elif index == 3:
            self.chart_page.refresh(preserve=True)
        elif index == 4:
            self.export_page.refresh()
        elif index == 1:
            # 从其他页面返回时刷新（例如外部替换后）
            pass

    def show_tab(self, index: int):
        self.tabs.setCurrentIndex(index)

    def on_data_edited(self):
        """数据汇总中直接修改单元格/日期后调用。"""
        self.engine = CalcEngine(self.db)
        self.overview_page.refresh()
        self.data_page.refresh_styles()
        self.calc_page.dirty = True
        self.chart_page.dirty = True
        self.export_page.dirty = True
        self.statusBar().showMessage("已保存修改并重新计算。", 6000)

    def reload_after_mark(self, message: str):
        self.engine = CalcEngine(self.db)
        self.calc_page.refresh(preserve=True)
        self.overview_page.refresh()
        self.chart_page.dirty = True
        self.export_page.dirty = True
        self.statusBar().showMessage(message, 6000)

    def _after_bulk_change(self, message: str, switch_to: int = 1):
        self.engine = CalcEngine(self.db)
        self._refresh_all_pages()
        if switch_to is not None:
            self.tabs.setCurrentIndex(switch_to)
        self.statusBar().showMessage(message, 8000)

    # ------------------------------------------------------------ data input
    def action_manual_input(self):
        points = self.db.points()
        next_round = self.db.max_round() + 1
        last = self.db.last_date()
        default_date = (last + _dt.timedelta(days=1)) if last else _dt.date.today()
        dlg = ManualInputDialog(self, points, next_round, default_date, self.engine.policy)
        if dlg.exec_() != QDialog.Accepted:
            return
        rows = dlg.rows_result
        if not rows:
            QMessageBox.information(self, "提示", "本次没有可保存的数据。")
            return
        try:
            self.db.add_manual_round(next_round, dlg.result_date, rows)
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"保存本次观测失败：\n{exc}")
            return
        self._after_bulk_change(f"已保存第{next_round}次观测，并自动重新计算。", switch_to=1)

    def action_import_table(self):
        start_dir = self.project_dir if os.path.isdir(self.project_dir) else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self, "选择监测数据 Excel 表格", start_dir, "Excel 工作簿 (*.xlsx *.xlsm)")
        if not path:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            parsed = parse_workbook(path)
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "读取失败", f"读取 Excel 文件失败：\n{exc}")
            return
        QApplication.restoreOverrideCursor()

        if parsed.issues:
            rows = [i.as_row() for i in parsed.issues]
            intro = (
                f"在导入表格中发现 {len(rows)} 处不合法字符或格式问题，已取消导入。\n"
                "请按“工作表 / 单元格 / 点位 / 观测期次”定位并修正后重新导入：\n"
                "（坐标/高程只允许非负数字与小数点，不能包含字母、正负号、空格等字符）"
            )
            dlg = ErrorListDialog(
                self, "存在不合法数据", intro,
                ["工作表", "单元格", "点位", "观测期次", "原始内容", "问题"],
                rows, width=1040, height=520)
            dlg.exec_()
            return

        if not (parsed.h or parsed.v):
            QMessageBox.warning(self, "无法导入", "文件中没有可导入的监测数据（未找到任何点位数据）。")
            return

        # 按绝对期次做重复校验：对同期次下日期、水平 X/Y、竖向 H 逐项比对
        comparison = self.db.inspect_rounds(parsed)
        existing_rounds = set(comparison["existing_rounds"])
        existing_points = set(self.db.points())
        imp_rounds = set(comparison["imported_rounds"])
        dup_rounds = list(comparison["duplicate_rounds"])
        identical_rounds = list(comparison["identical_rounds"])
        conflict_rounds = list(comparison["conflict_rounds"])
        new_rounds = list(comparison["new_rounds"])
        total_after = len(existing_rounds | imp_rounds)

        def _rounds_brief(nums) -> str:
            arr = sorted({int(n) for n in nums})
            if not arr:
                return ""
            spans = []
            start = prev = arr[0]
            for n in arr[1:]:
                if n == prev + 1:
                    prev = n
                    continue
                spans.append((start, prev))
                start = prev = n
            spans.append((start, prev))
            return "、".join(f"第{a}次" if a == b else f"第{a}～{b}次" for a, b in spans)

        def _kind_line(label: str, is_h: bool) -> Optional[str]:
            present = parsed.h is not None if is_h else parsed.v is not None
            data = parsed.h if is_h else parsed.v
            mn, mx = parsed.h_span() if is_h else parsed.v_span()
            if not present or not mx:
                return None
            cnt = len({int(k) for mp in (data or {}).values() for k in mp})
            pts = len(data or {})
            if mn == 1 and cnt == mx:
                return f"· {label}：{mx} 次观测，{pts} 个监测点"
            return f"· {label}：第{mn}～{mx}次（共 {cnt} 期），{pts} 个监测点"

        lines = []
        if imp_rounds:
            mn_all, mx_all = min(imp_rounds), max(imp_rounds)
            if mn_all == 1 and len(imp_rounds) == mx_all:
                lines.append(f"已检测到 {mx_all} 次观测。")
            else:
                lines.append(
                    f"已检测到第{mn_all}～{mx_all}次观测（共 {len(imp_rounds)} 期）。")
        else:
            lines.append("已检测到 0 次观测。")
        for label, is_h in (("水平位移监测数据", True), ("竖向位移监测数据", False)):
            ln = _kind_line(label, is_h)
            if ln:
                lines.append(ln)
        if existing_rounds:
            ex_mn, ex_mx = min(existing_rounds), max(existing_rounds)
            ex_span = f"（第{ex_mn}～{ex_mx}次）" if len(existing_rounds) > 1 else f"（第{ex_mx}次）"
            lines.append("")
            lines.append(f"当前工程已录入 {len(existing_rounds)} 期观测{ex_span}。")
            parts = []
            if dup_rounds:
                seg = f"{len(dup_rounds)} 期与已有期次重复"
                if identical_rounds and conflict_rounds:
                    seg += (f"（逐项比对完全一致 {len(identical_rounds)} 期，"
                            f"数据不一致 {len(conflict_rounds)} 期）")
                elif conflict_rounds:
                    seg += f"（逐项比对数据不一致 {len(conflict_rounds)} 期）"
                else:
                    seg += "（逐项比对完全一致）"
                parts.append(seg)
            if new_rounds:
                parts.append(f"新增 {len(new_rounds)} 期")
            if parts:
                lines.append("本次提交：" + "；".join(parts) + f"；导入后工程共 {total_after} 期观测。")
        if parsed.warnings:
            lines.append("")
            lines.extend(parsed.warnings[:4])
        QMessageBox.information(self, "检测到观测次数", "\n".join(lines))

        # 重复期次存在字段差异：先让用户选择；选择前不进行任何写入
        conflict_action = "keep"
        if conflict_rounds:
            dlg = RoundConflictDialog(
                self, comparison["conflicts"],
                new_round_count=len(new_rounds),
                identical_count=len(identical_rounds))
            if dlg.exec_() != QDialog.Accepted or dlg.choice not in ("keep", "overwrite"):
                return
            conflict_action = dlg.choice
        elif dup_rounds:
            dup_txt = (
                f"检测到 {len(dup_rounds)} 期与已有期次重复提交（{_rounds_brief(dup_rounds)}），"
                "所有数据字段逐项比对完全一致，不会重复累加。"
            )
            if not new_rounds:
                QMessageBox.information(
                    self, "重复提交检查",
                    dup_txt + "\n本次不写入任何数据，工程数据保持不变。")
                self.statusBar().showMessage(
                    f"{len(dup_rounds)} 期重复提交数据逐项一致，不会重复累加，未写入任何数据。", 6000)
                return

        if not conflict_rounds and self.db.has_any_data():
            parts = []
            if dup_rounds:
                parts.append(
                    f"其中 {len(dup_rounds)} 期与已有期次重复，数据逐项比对完全一致，不会重复累加")
            if new_rounds:
                parts.append(f"新增 {len(new_rounds)} 期观测")
            msg = (
                f"当前工程已录入 {len(existing_rounds)} 期观测。\n"
                f"本次表格覆盖 {len(imp_rounds)} 期观测"
                + (f"（第{min(imp_rounds)}～{max(imp_rounds)}次）" if imp_rounds else "")
                + "。"
                + ("\n" + "；".join(parts) + "。" if parts else "")
                + f"\n导入完成后工程共 {total_after} 期观测。是否继续导入？"
            )
            ret = QMessageBox.question(
                self, "导入确认", msg,
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if ret != QMessageBox.Yes:
                return

        skip_rounds = set(conflict_rounds) if conflict_action == "keep" else set()
        will_write = len(new_rounds) + (len(conflict_rounds) if conflict_action == "overwrite" else 0)
        if conflict_rounds and will_write == 0:
            QMessageBox.information(
                self, "已保留原本数据",
                f"已保留 {len(conflict_rounds)} 期不一致重复期次（{_rounds_brief(conflict_rounds)}）的原本数据，"
                "本次未写入或覆盖任何数据。")
            self.statusBar().showMessage(
                f"已保留 {len(conflict_rounds)} 期原本数据，未变更工程数据。", 6000)
            return

        new_msgs = new_point_messages(parsed, existing_points=existing_points,
                                      skip_rounds=skip_rounds)
        if new_msgs:
            QMessageBox.information(
                self, "发现新增监测点",
                "\n".join(new_msgs) + "\n\n新增点以其第一次开始监测的观测值作为初始值（起算）。")

        miss = missing_items(
            parsed,
            existing_starts={"H": self.engine.h_starts, "V": self.engine.v_starts},
            skip_rounds=skip_rounds,
        )
        policy = self.engine.policy
        if miss:
            dlg = MissingPolicyDialog(self, miss, policy)
            if dlg.exec_() != QDialog.Accepted:
                return
            policy = dlg.policy

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            summary = self.db.merge_import(parsed, policy, conflict_action=conflict_action)
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "导入失败", f"写入工程数据库失败：\n{exc}")
            return
        QApplication.restoreOverrideCursor()
        hc = parsed.h_max_obs if parsed.h is not None else None
        vc = parsed.v_max_obs if parsed.v is not None else None
        parts = []
        if summary["new_rounds"]:
            parts.append(f"新增 {len(summary['new_rounds'])} 期")
        if summary["overwritten_rounds"]:
            parts.append(f"按所选覆盖 {len(summary['overwritten_rounds'])} 期不一致重复数据")
        if summary["kept_rounds"]:
            parts.append(f"保留 {len(summary['kept_rounds'])} 期原本数据")
        if summary["identical_rounds"]:
            parts.append(f"{len(summary['identical_rounds'])} 期重复提交数据一致（未重复累加）")
        if not parts:
            parts.append("未变更期次")
        self._after_bulk_change(
            f"导入完成：{'；'.join(parts)}；工程现有 {summary['total_rounds']} 期观测"
            f"（水平 {hc if hc is not None else 0} 次、竖向 {vc if vc is not None else 0} 次）。",
            switch_to=1)

    # ------------------------------------------------------------ settings
    def open_settings(self):
        dlg = SettingsDialog(self, self.meta)
        if dlg.exec_() != QDialog.Accepted:
            return
        self.db.set_meta(dlg.result_meta)
        self.db.touch()
        self.engine = CalcEngine(self.db)
        self._refresh_all_pages()
        self.statusBar().showMessage("工程设置已保存。", 6000)

    # ------------------------------------------------------------ export
    def run_export(self, start: int, end: int, path: str):
        progress = QProgressDialog("正在生成监测报表，请稍候…", "", 0, 100, self)
        progress.setCancelButton(None)
        progress.setWindowTitle("生成监测报表")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setValue(0)
        progress.show()
        QApplication.processEvents()

        def cb(done: int, total: int):
            pct = int(done * 100 / max(1, total))
            progress.setValue(min(100, pct))
            progress.setLabelText(f"正在生成监测报表（{done}/{total} 期）…")
            QApplication.processEvents()

        try:
            info = generate_report(self.db, path, start, end, progress_cb=cb)
            progress.setValue(100)
            progress.close()
        except Exception as exc:
            progress.close()
            QMessageBox.critical(
                self, "生成失败",
                f"生成监测报表失败：\n{exc}\n\n{traceback.format_exc(limit=3)}")
            return
        self.export_page.refresh()
        desc = (f"输出范围：第 {info.get('first_round')} 次 ～ 第 {info.get('last_round')} 次"
                f"（水平位移 {info['h_blocks']} 期，竖向位移 {info['v_blocks']} 期）。\n"
                f"工作表：水平位移监测报表、竖向位移监测报表。")
        dlg = ReportDoneDialog(self, info["path"], desc)
        dlg.exec_()
        self.statusBar().showMessage(f"报表已生成：{info['path']}", 10000)

    # ------------------------------------------------------------ close
    def closeEvent(self, event):
        try:
            self.db.close()
        except Exception:
            pass
        self.controller.on_window_closed(self)
        super().closeEvent(event)

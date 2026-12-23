# -*- coding: utf-8 -*-
"""Excel 监测数据表解析与导入前检查。

支持模板格式：
  1) “水平位移监测数据”表：第 1 行观测时间，第 2 行观测期次（初始值 / 第2次 / 第3次…），
     第 3 行 X/Y 子表头，第 4 行起每行一个监测点；每个期次占相邻两列（X、Y）。
     期次表头可从任意第 N 次开始（分段提交，如第14次～第84次），按绝对期次解析。
  2) “竖向位移监测数据”表：第 1 行表头（点名 / 初始值 / 观测值N…），
     第 2 行起每行一个监测点，每个期次占一列；期次按首个可识别表头定位起始期次，
     其后按列顺序逐列对齐（源表个别表头笔误不影响数据归属）。

所有表头按列位置解析（与模板一致），避免模板表头文字误差导致列错位。
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.utils import column_index_from_string, get_column_letter

from .validators import (
    describe_invalid_chars,
    is_valid_point_name,
    normalize_point_name,
    point_seq,
    validate_number_cell,
)

H_SHEET = "水平位移监测数据"
V_SHEET = "竖向位移监测数据"


@dataclass
class ImportIssue:
    sheet: str
    cell: str
    point: str = ""
    obs: str = ""
    raw: str = ""
    problem: str = ""

    def as_row(self) -> Tuple[str, str, str, str, str, str]:
        return (self.sheet, self.cell, self.point or "-", self.obs or "-", self.raw, self.problem)


@dataclass
class ParsedWorkbook:
    path: str = ""
    h: Optional[Dict[str, Dict[int, Tuple[float, float]]]] = None
    v: Optional[Dict[str, Dict[int, float]]] = None
    dates: Dict[int, str] = field(default_factory=dict)  # round -> ISO date
    h_max_obs: int = 0
    v_max_obs: int = 0
    h_min_obs: int = 0
    v_min_obs: int = 0
    h_present_points: List[str] = field(default_factory=list)
    v_present_points: List[str] = field(default_factory=list)
    issues: List[ImportIssue] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    h_sheet_name: str = ""
    v_sheet_name: str = ""

    @property
    def ok(self) -> bool:
        return not self.issues and (self.h is not None or self.v is not None)

    def obs_counts(self) -> Tuple[int, int]:
        return self.h_max_obs, self.v_max_obs

    def h_span(self) -> Tuple[int, int]:
        """水平位移本文件覆盖的实际观测期次范围 (起始, 结束)，无数据时返回 (0, 0)。"""
        return (self.h_min_obs, self.h_max_obs) if self.h_max_obs else (0, 0)

    def v_span(self) -> Tuple[int, int]:
        return (self.v_min_obs, self.v_max_obs) if self.v_max_obs else (0, 0)

    def missing_cells(self, kind: str) -> List[Tuple[str, int]]:
        """返回已开始监测但后续缺失的 (点位, 期次) 列表。"""
        data = self.h if kind == "H" else self.v
        if not data:
            return []
        max_obs = self.h_max_obs if kind == "H" else self.v_max_obs
        out = []
        for pt, mp in data.items():
            if not mp:
                continue
            first = min(mp)
            for k in range(first, max_obs + 1):
                if k not in mp:
                    out.append((pt, k))
        return out


def _round_label(text: Any) -> Optional[int]:
    """解析期次表头：初始值→1，第N次/观测值N→N；无法识别返回 None。"""
    s = str(text).strip()
    if s == "初始值" or s.startswith("初始值"):
        return 1
    m = re.fullmatch(r"第\s*(\d+)\s*次", s)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"观测值\s*(\d+)", s)
    if m:
        return int(m.group(1))
    return None


def _is_blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v == "")


def _raw_str(v: Any) -> str:
    if isinstance(v, str):
        return v
    return "" if v is None else str(v)


def find_data_sheets(wb) -> Tuple[Optional[str], Optional[str]]:
    h_name = v_name = None
    for name in wb.sheetnames:
        compact = re.sub(r"\s+", "", name)
        if compact == H_SHEET or ("水平" in name and "数据" in name and "报表" not in name):
            if h_name is None:
                h_name = name
        elif compact == V_SHEET or (("竖向" in name or "垂直" in name) and "数据" in name and "报表" not in name):
            if v_name is None:
                v_name = name
    return h_name, v_name


class _DateResolver:
    """解析观测时间行：优先用 Excel 缓存值，其次解析 =B1+1 这类简单日期公式。"""

    def __init__(self, ws_formula, ws_cached):
        self.wsf = ws_formula
        self.wsc = ws_cached
        self._cache: Dict[Tuple[int, int], Optional[_dt.date]] = {}

    def resolve(self, row: int, col: int, seen=None) -> Optional[_dt.date]:
        key = (row, col)
        if key in self._cache:
            return self._cache[key]
        seen = seen or set()
        if key in seen:
            return None
        seen = seen | {key}
        result = None
        try:
            cached = self.wsc.cell(row, col).value if self.wsc is not None else None
        except Exception:
            cached = None
        result = self._coerce(cached)

        raw = None
        try:
            raw = self.wsf.cell(row, col).value if self.wsf is not None else None
        except Exception:
            raw = None
        if result is None:
            result = self._coerce(raw)
        if result is None and isinstance(raw, str):
            s = raw.strip()
            if s.startswith("="):
                m = re.fullmatch(r"=\s*\$?([A-Za-z]{1,3})\$?(\d+)\s*\+\s*(\d+)", s)
                if m:
                    ref_col = column_index_from_string(m.group(1).upper())
                    ref_row = int(m.group(2))
                    add = int(m.group(3))
                    base = self.resolve(ref_row, ref_col, seen)
                    if base is not None:
                        result = base + _dt.timedelta(days=add)
            else:
                m = re.match(r"^(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})", s)
                if m:
                    try:
                        result = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                    except ValueError:
                        result = None
        self._cache[key] = result
        return result

    @staticmethod
    def _coerce(v: Any) -> Optional[_dt.date]:
        if isinstance(v, _dt.datetime):
            return v.date()
        if isinstance(v, _dt.date):
            return v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            # 未设置日期格式的 Excel 序列值
            if 20000 <= float(v) <= 80000:
                try:
                    return (_dt.date(1899, 12, 30) + _dt.timedelta(days=int(v)))
                except Exception:
                    return None
        return None


def parse_horizontal_sheet(ws, ws_cached, parsed: ParsedWorkbook, sheet_label: str):
    """解析水平位移监测数据表。"""
    max_row = ws.max_row
    max_col = ws.max_column
    header_row = None
    for r in range(1, min(max_row, 20) + 1):
        a = ws.cell(r, 1).value
        if isinstance(a, str) and a.strip() == "点号":
            header_row = r
            break
    if header_row is None:
        parsed.issues.append(ImportIssue(sheet_label, "A1", problem="未找到表头“点号”，无法识别水平位移数据表"))
        return

    # 读取观测期次标签（初始值 / 第N次），支持从任意期次开始的分段数据表
    labels: Dict[int, int] = {}
    for c in range(2, max_col + 1):
        v = ws.cell(header_row, c).value
        if v is None:
            continue
        k = _round_label(v)
        if k is not None and k not in labels:
            labels[k] = c
    if not labels:
        parsed.issues.append(
            ImportIssue(sheet_label, f"B{header_row}",
                        problem="未找到观测期次表头（初始值 / 第N次），无法识别水平位移数据表"))
        return
    label_items = sorted(labels.items())
    max_obs_header = label_items[-1][0]
    min_label_round = label_items[0][0]
    # 每个期次应占相邻两列，检查表头是否被截断
    for k, c in label_items:
        if c + 1 > max_col:
            parsed.issues.append(
                ImportIssue(sheet_label, f"{get_column_letter(c)}{header_row}", obs=f"第{k}次",
                            problem="表头缺少 Y 列")
            )

    # 子表头 X/Y 检查（仅提示，按位置取数）
    sub_row = header_row + 1
    if sub_row <= max_row:
        for k in sorted({min_label_round, max_obs_header}):
            c = labels.get(k)
            if c and c + 1 <= max_col:
                xlab = str(ws.cell(sub_row, c).value or "").strip().upper()
                ylab = str(ws.cell(sub_row, c + 1).value or "").strip().upper()
                if (xlab, ylab) != ("X", "Y"):
                    parsed.warnings.append(
                        f"{sheet_label}：第{k}次观测子表头为“{xlab}/{ylab}”，已按 X/Y 列位置解析"
                    )

    data: Dict[str, Dict[int, Tuple[float, float]]] = {}
    date_resolver = _DateResolver(ws, ws_cached)
    date_row = header_row - 1
    if date_row >= 1:
        for k, c in label_items:
            d = date_resolver.resolve(date_row, c)
            if d is not None:
                parsed.dates[k] = d.isoformat()

    present_points: List[str] = []
    max_data_col = max_col
    for r in range(header_row + 2, max_row + 1):
        raw_name = ws.cell(r, 1).value
        name = normalize_point_name(raw_name)
        if name is None:
            # 无点位名但其他列有值 → 报错
            has_any = False
            for c in range(2, min(max_data_col, max(c for _, c in label_items) + 1) + 1):
                if not _is_blank(ws.cell(r, c).value):
                    has_any = True
                    break
            if has_any:
                parsed.issues.append(
                    ImportIssue(sheet_label, f"A{r}", problem="该行有点位数据但缺少点号")
                )
            continue
        if not is_valid_point_name(name):
            parsed.issues.append(
                ImportIssue(sheet_label, f"A{r}", point=name, raw=str(raw_name),
                            problem="点号命名不符合规则（应为 JC1、JC2…）")
            )
            continue
        if name in present_points:
            parsed.issues.append(
                ImportIssue(sheet_label, f"A{r}", point=name, raw=str(raw_name), problem="点号重复")
            )
            continue
        present_points.append(name)
        mp: Dict[int, Tuple[float, float]] = {}
        for k, c in label_items:
            if c + 1 > max_col:
                continue
            cx = ws.cell(r, c).value
            cy = ws.cell(r, c + 1).value
            if _is_blank(cx) and _is_blank(cy):
                continue
            obs_label = "初始值" if k == 1 else f"第{k}次"
            if _is_blank(cx) or _is_blank(cy):
                missing_part = "X" if _is_blank(cx) else "Y"
                parsed.issues.append(
                    ImportIssue(sheet_label, f"{get_column_letter(c if _is_blank(cx) else c + 1)}{r}",
                                point=name, obs=obs_label, raw=_raw_str(cx if _is_blank(cy) else cy),
                                problem=f"坐标不完整：缺少 {missing_part}（X、Y 必须同时填写）")
                )
                continue
            vx, ex, chx = validate_number_cell(cx)
            vy, ey, chy = validate_number_cell(cy)
            if ex:
                parsed.issues.append(
                    ImportIssue(sheet_label, f"{get_column_letter(c)}{r}", point=name, obs=obs_label,
                                raw=_raw_str(cx), problem=ex)
                )
            if ey:
                parsed.issues.append(
                    ImportIssue(sheet_label, f"{get_column_letter(c + 1)}{r}", point=name, obs=obs_label,
                                raw=_raw_str(cy), problem=ey)
                )
            if ex is None and ey is None and vx is not None and vy is not None:
                mp[k] = (vx, vy)
        if mp:
            data[name] = mp

    # 检查表头范围之外是否还有数据
    header_limit = max(c for _, c in label_items) + 1
    if header_limit < max_col:
        for r in range(header_row + 2, max_row + 1):
            for c in range(header_limit + 1, max_col + 1):
                val = ws.cell(r, c).value
                if not _is_blank(val):
                    parsed.issues.append(
                        ImportIssue(sheet_label, f"{get_column_letter(c)}{r}",
                                    point=normalize_point_name(ws.cell(r, 1).value) or "",
                                    raw=_raw_str(val), problem="该列超出表头观测期次范围，无法识别")
                    )
                    break

    data_rounds = [k for mp in data.values() for k in mp]
    parsed.h = data
    parsed.h_min_obs = min(data_rounds) if data_rounds else 0
    parsed.h_max_obs = max(data_rounds) if data_rounds else 0
    parsed.h_present_points = present_points
    # 仅保留实际数据范围内的日期（模板末尾可能带有多余空表头及占位日期）
    if parsed.h_max_obs:
        parsed.dates = {k: v for k, v in parsed.dates.items()
                        if parsed.h_min_obs <= k <= parsed.h_max_obs}
    else:
        parsed.dates = {}
    parsed.h_sheet_name = sheet_label


def parse_vertical_sheet(ws, parsed: ParsedWorkbook, sheet_label: str):
    """解析竖向位移监测数据表（支持 观测值N / 第N次 / 初始值 表头及分段文件）。"""
    max_row = ws.max_row
    max_col = ws.max_column
    header_row = None
    for r in range(1, min(max_row, 20) + 1):
        a = ws.cell(r, 1).value
        if isinstance(a, str) and a.strip() == "点名":
            header_row = r
            break
    if header_row is None:
        parsed.issues.append(ImportIssue(sheet_label, "A1", problem="未找到表头“点名”，无法识别竖向位移数据表"))
        return

    # 竖向表每个期次占一列：以首个可识别表头定位起始期次，其后各非空数据列按列顺序
    # 依次对应后续期次（源表个别表头可能笔误/重复，按列序对齐可避免整体错位）
    first_col = None
    start_round = None
    for c in range(2, max_col + 1):
        v = ws.cell(header_row, c).value
        if v is None or not str(v).strip():
            continue
        k = _round_label(v)
        if k is not None and first_col is None:
            first_col, start_round = c, k
            break
    if first_col is None:
        parsed.issues.append(
            ImportIssue(sheet_label, f"B{header_row}",
                        problem="未找到观测期次表头（初始值 / 观测值N），无法识别竖向位移数据表"))
        return

    # 找到实际存在数据的最后一列，尾部的空模板表头不参与期次映射
    last_data_col = 1
    for r in range(header_row + 1, max_row + 1):
        for c in range(first_col, max_col + 1):
            if not _is_blank(ws.cell(r, c).value):
                if c > last_data_col:
                    last_data_col = c
    labels: Dict[int, int] = {}
    mismatches = []
    if last_data_col >= first_col:
        for c in range(first_col, last_data_col + 1):
            k = start_round + (c - first_col)
            labels[k] = c
            hv = ws.cell(header_row, c).value
            if hv is not None and str(hv).strip():
                parsed_k = _round_label(hv)
                if parsed_k != k:
                    mismatches.append((c, str(hv).strip(), k))
    if mismatches:
        c0, txt0, exp0 = mismatches[0]
        parsed.warnings.append(
            f"{sheet_label}：表头期次与列顺序不一致（如 {get_column_letter(c0)}{header_row} 为“{txt0}”，"
            f"按列序应为第{exp0}次），已按首列第{start_round}次逐列对齐")
    label_items = sorted(labels.items())

    data: Dict[str, Dict[int, float]] = {}
    present_points: List[str] = []
    for r in range(header_row + 1, max_row + 1):
        raw_name = ws.cell(r, 1).value
        name = normalize_point_name(raw_name)
        if name is None:
            has_any = False
            for _, c in label_items:
                if not _is_blank(ws.cell(r, c).value):
                    has_any = True
                    break
            if has_any:
                parsed.issues.append(ImportIssue(sheet_label, f"A{r}", problem="该行有观测数据但缺少点号"))
            continue
        if not is_valid_point_name(name):
            parsed.issues.append(
                ImportIssue(sheet_label, f"A{r}", point=name, raw=str(raw_name),
                            problem="点号命名不符合规则（应为 JC1、JC2…）")
            )
            continue
        if name in present_points:
            parsed.issues.append(
                ImportIssue(sheet_label, f"A{r}", point=name, raw=str(raw_name), problem="点号重复")
            )
            continue
        present_points.append(name)
        mp: Dict[int, float] = {}
        for k, c in label_items:
            val = ws.cell(r, c).value
            if _is_blank(val):
                continue
            obs_label = "初始值" if k == 1 else f"第{k}次"
            v, err, _chars = validate_number_cell(val)
            if err:
                parsed.issues.append(
                    ImportIssue(sheet_label, f"{get_column_letter(c)}{r}", point=name, obs=obs_label,
                                raw=_raw_str(val), problem=err)
                )
            elif v is not None:
                mp[k] = v
        if mp:
            data[name] = mp

    data_rounds = [k for mp in data.values() for k in mp]
    parsed.v = data
    parsed.v_min_obs = min(data_rounds) if data_rounds else 0
    parsed.v_max_obs = max(data_rounds) if data_rounds else 0
    parsed.v_present_points = present_points
    parsed.v_sheet_name = sheet_label


def parse_workbook(path: str) -> ParsedWorkbook:
    parsed = ParsedWorkbook(path=path)
    try:
        wb = openpyxl.load_workbook(path, data_only=False)
    except Exception as exc:
        parsed.issues.append(ImportIssue("", "", problem=f"无法打开 Excel 文件：{exc}"))
        return parsed
    wb_cached = None
    try:
        try:
            wb_cached = openpyxl.load_workbook(path, data_only=True)
        except Exception:
            wb_cached = None
        h_name, v_name = find_data_sheets(wb)
        if h_name is None and v_name is None:
            parsed.issues.append(
                ImportIssue("", "", problem="未找到“水平位移监测数据”或“竖向位移监测数据”工作表，请使用模板格式")
            )
            return parsed
        if h_name:
            parse_horizontal_sheet(wb[h_name], wb_cached[h_name] if wb_cached else None, parsed, h_name)
        if v_name:
            parse_vertical_sheet(wb[v_name], parsed, v_name)
    finally:
        try:
            wb.close()
        except Exception:
            pass
        if wb_cached is not None:
            try:
                wb_cached.close()
            except Exception:
                pass
    return parsed


# --------------------------------------------------------------------------
# 结构分析：新增点 / 缺失观测
# --------------------------------------------------------------------------
def new_point_messages(parsed: ParsedWorkbook, existing_points=None,
                       skip_rounds=None) -> List[str]:
    """生成“于第X次检测开始，新增JCXX”提示文本（合并水平/竖向相同情形）。

    existing_points: 工程中已有的点位集合；已有工程后再提交分段数据时，
    已有旧点不再误报为新增点。
    skip_rounds: 本次不导入的期次（如选择保留原本数据的不一致重复期次）。
    """
    existing = set(existing_points or [])
    skip = {int(k) for k in (skip_rounds or ())}
    groups: Dict[Tuple[int, Tuple[str, ...]], set] = {}
    for kind, data, label in (("H", parsed.h, "水平位移"), ("V", parsed.v, "竖向位移")):
        if not data:
            continue
        starts: Dict[int, List[str]] = {}
        for pt, mp in data.items():
            if not mp or pt in existing:
                continue
            rounds = [int(k) for k in mp if int(k) not in skip]
            if not rounds:
                continue
            first = min(rounds)
            if first > 1:
                starts.setdefault(first, []).append(pt)
        for k, pts in starts.items():
            pts_sorted = tuple(sorted(set(pts), key=point_seq))
            groups.setdefault((k, pts_sorted), set()).add(label)
    lines = []
    for (k, pts), labels in sorted(groups.items()):
        suffix = "、".join(sorted(labels, key=lambda s: 0 if s == "水平位移" else 1))
        lines.append(f"于第{k}次检测开始，新增{'、'.join(pts)}（{suffix}）")
    return lines


@dataclass
class MissingItem:
    point: str
    obs: List[int]
    types: List[str]

    def message(self) -> str:
        obs_txt = "、".join(str(k) for k in self.obs)
        return f"{self.point} 的第{obs_txt}次观测缺失（{'、'.join(self.types)}）"


def missing_items(parsed: ParsedWorkbook, existing_starts=None,
                  skip_rounds=None) -> List[MissingItem]:
    """聚合水平/竖向的缺失观测，生成提示条目。

    existing_starts: {"H": {点: 首次观测期次}, "V": {...}}；分段提交时结合工程
    已有起始期次，避免把“尚未开始监测”误判为缺失，也能发现已有旧点在本次
    期次范围内的空缺。
    skip_rounds: 本次不导入（保留原本数据）的期次，不参与缺失提示。
    """
    existing_starts = existing_starts or {}
    skip = {int(k) for k in (skip_rounds or ())}
    by_point: Dict[str, Dict[str, List[int]]] = {}
    for kind, data, label in (("H", parsed.h, "水平位移"), ("V", parsed.v, "竖向位移")):
        if data is None:
            continue
        min_obs = parsed.h_min_obs if kind == "H" else parsed.v_min_obs
        max_obs = parsed.h_max_obs if kind == "H" else parsed.v_max_obs
        if not max_obs:
            continue
        present = parsed.h_present_points if kind == "H" else parsed.v_present_points
        starts = existing_starts.get(kind) or {}
        names = set(data.keys()) | (set(present) & set(starts.keys()))
        for pt in names:
            mp_all = data.get(pt, {})
            mp = {int(k): v for k, v in mp_all.items() if int(k) not in skip}
            first_file = min(mp) if mp else None
            old_first = starts.get(pt)
            if old_first is not None:
                first = min(old_first, first_file) if first_file is not None else old_first
            elif first_file is not None:
                first = first_file
            else:
                continue
            start_k = max(first, min_obs)
            covered = set(mp)
            covered.update(k for k in skip if start_k <= k <= max_obs)
            miss = [k for k in range(start_k, max_obs + 1) if k not in covered]
            if miss:
                by_point.setdefault(pt, {})[label] = miss
    out: List[MissingItem] = []
    for pt in sorted(by_point, key=point_seq):
        type_map = by_point[pt]
        # 按缺失期次组合分组
        combos: Dict[Tuple[int, ...], List[str]] = {}
        for label, miss in type_map.items():
            combos.setdefault(tuple(miss), []).append(label)
        for miss_t, labels in combos.items():
            out.append(MissingItem(
                point=pt,
                obs=list(miss_t),
                types=sorted(labels, key=lambda s: 0 if s == "水平位移" else 1),
            ))
    return out


def validation_error_count(parsed: ParsedWorkbook) -> int:
    return len(parsed.issues)

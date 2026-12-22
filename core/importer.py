# -*- coding: utf-8 -*-
"""Excel 监测数据表解析与导入前检查。

支持模板格式：
  1) “水平位移监测数据”表：第 1 行观测时间，第 2 行观测期次（初始值 / 第2次 / 第3次…），
     第 3 行 X/Y 子表头，第 4 行起每行一个监测点；每个期次占相邻两列（X、Y）。
  2) “竖向位移监测数据”表：第 1 行表头（点名 / 初始值 / 观测值2 / 观测值3…），
     第 2 行起每行一个监测点，每个期次占一列。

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
    issues: List[ImportIssue] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    h_sheet_name: str = ""
    v_sheet_name: str = ""

    @property
    def ok(self) -> bool:
        return not self.issues and (self.h is not None or self.v is not None)

    def obs_counts(self) -> Tuple[int, int]:
        return self.h_max_obs, self.v_max_obs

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

    # 读取观测期次标签，位置为主：第 n 次起始列 = 2n
    labels: Dict[int, int] = {}
    for c in range(2, max_col + 1):
        v = ws.cell(header_row, c).value
        if v is None:
            continue
        s = str(v).strip()
        if s == "初始值":
            labels.setdefault(1, c)
        else:
            m = re.fullmatch(r"第\s*(\d+)\s*次", s)
            if m:
                labels.setdefault(int(m.group(1)), c)
    if 1 not in labels:
        parsed.issues.append(ImportIssue(sheet_label, f"B{header_row}", problem="未找到“初始值”表头"))
        return
    max_obs_header = max(labels) if labels else 0
    # 每个期次应占相邻两列，检查表头是否被截断
    for k in sorted(labels):
        c = labels[k]
        if c + 1 > max_col:
            parsed.issues.append(
                ImportIssue(sheet_label, f"{get_column_letter(c)}{header_row}", obs=f"第{k}次",
                            problem="表头缺少 Y 列")
            )

    # 子表头 X/Y 检查（仅提示，按位置取数）
    sub_row = header_row + 1
    if sub_row <= max_row:
        for k in (1, max_obs_header):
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
        for k in range(1, max_obs_header + 1):
            c = labels.get(k)
            if c is None:
                continue
            d = date_resolver.resolve(date_row, c)
            if d is not None:
                parsed.dates[k] = d.isoformat()

    max_data_col = max_col
    for r in range(header_row + 2, max_row + 1):
        raw_name = ws.cell(r, 1).value
        name = normalize_point_name(raw_name)
        if name is None:
            # 无点位名但其他列有值 → 报错
            has_any = False
            for c in range(2, min(max_data_col, 2 * max_obs_header + 1) + 1):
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
        if name in data:
            parsed.issues.append(
                ImportIssue(sheet_label, f"A{r}", point=name, raw=str(raw_name), problem="点号重复")
            )
            continue
        mp: Dict[int, Tuple[float, float]] = {}
        for k in range(1, max_obs_header + 1):
            c = labels.get(k)
            if c is None or c + 1 > max_col:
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
    if max_obs_header > 0:
        limit = 2 * max_obs_header + 1
        for r in range(header_row + 2, max_row + 1):
            for c in range(limit + 1, max_col + 1):
                val = ws.cell(r, c).value
                if not _is_blank(val):
                    parsed.issues.append(
                        ImportIssue(sheet_label, f"{get_column_letter(c)}{r}",
                                    point=normalize_point_name(ws.cell(r, 1).value) or "",
                                    raw=_raw_str(val), problem="该列超出表头观测期次范围，无法识别")
                    )
                    break

    parsed.h = data
    parsed.h_max_obs = max((max(mp) for mp in data.values() if mp), default=0)
    parsed.h_sheet_name = sheet_label


def parse_vertical_sheet(ws, parsed: ParsedWorkbook, sheet_label: str):
    """解析竖向位移监测数据表。"""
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
    # 表头最后一列
    last_header_col = 1
    for c in range(2, max_col + 1):
        if not _is_blank(ws.cell(header_row, c).value):
            last_header_col = c
    if last_header_col < 2:
        parsed.issues.append(ImportIssue(sheet_label, f"B{header_row}", problem="未找到“初始值”表头"))
        return
    first_label = str(ws.cell(header_row, 2).value or "").strip()
    if "初始" not in first_label:
        parsed.warnings.append(f"{sheet_label}：B{header_row} 表头为“{first_label}”，已按初始值列解析")
    max_obs_header = last_header_col - 1

    data: Dict[str, Dict[int, float]] = {}
    for r in range(header_row + 1, max_row + 1):
        raw_name = ws.cell(r, 1).value
        name = normalize_point_name(raw_name)
        if name is None:
            has_any = False
            for c in range(2, min(max_col, last_header_col) + 1):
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
        if name in data:
            parsed.issues.append(
                ImportIssue(sheet_label, f"A{r}", point=name, raw=str(raw_name), problem="点号重复")
            )
            continue
        mp: Dict[int, float] = {}
        for k in range(1, max_obs_header + 1):
            c = k + 1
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

    parsed.v = data
    parsed.v_max_obs = max((max(mp) for mp in data.values() if mp), default=0)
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
def new_point_messages(parsed: ParsedWorkbook) -> List[str]:
    """生成“于第X次检测开始，新增JCXX”提示文本（合并水平/竖向相同情形）。"""
    groups: Dict[Tuple[int, Tuple[str, ...]], set] = {}
    for kind, data, label in (("H", parsed.h, "水平位移"), ("V", parsed.v, "竖向位移")):
        if not data:
            continue
        starts: Dict[int, List[str]] = {}
        for pt, mp in data.items():
            if not mp:
                continue
            first = min(mp)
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


def missing_items(parsed: ParsedWorkbook) -> List[MissingItem]:
    """聚合水平/竖向的缺失观测，生成提示条目。"""
    by_point: Dict[str, Dict[str, List[int]]] = {}
    for kind, data, label in (("H", parsed.h, "水平位移"), ("V", parsed.v, "竖向位移")):
        if not data:
            continue
        max_obs = parsed.h_max_obs if kind == "H" else parsed.v_max_obs
        for pt, mp in data.items():
            if not mp:
                continue
            first = min(mp)
            miss = [k for k in range(first, max_obs + 1) if k not in mp]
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
